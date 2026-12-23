# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
An agent of the demo: it draws its figure with the turtle of turtlesim.

    demo_agent <alfa|beta|gamma> [--direct] [--story <story>]    one of the agents
    demo_agent owner    opens the session, closes it at the end
    demo_agent guard    a program of the robot: it keeps the turtle off the wall

The stories:
    turns   three agents ask together, each one draws in its turn
    time    alfa forgets to release and is asked to; beta stops working, and its
            time ends by itself; gamma draws
    guard   alfa drives into the wall; the guard acts on the turtle directly

With `--direct` it writes on the commands of the turtle with no reservation, as
agents do that know nothing of each other. The agents start together in both
cases: the difference is on the screen.
"""

import argparse
from importlib.util import find_spec
import sys
import time
from typing import Any

from geometry_msgs.msg import Twist
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy
from rclpy.qos import QoSProfile
from rosidl_runtime_py.utilities import get_message
from rosidl_runtime_py.utilities import get_service

from robot_reservation_interfaces.msg import ReservationEvent
from robot_reservation_interfaces.msg import ReservationState
from robot_reservation_interfaces.srv import RequestReservation
from robot_reservation_interfaces.srv import ReservationCommand
from robot_reservation_interfaces.srv import SetSession

# in the newer distributions the services of the turtle have a package of their own
TURTLE = 'turtlesim_msgs' if find_spec('turtlesim_msgs') else 'turtlesim'
SetPen: Any = get_service(TURTLE + '/srv/SetPen')
TeleportAbsolute: Any = get_service(TURTLE + '/srv/TeleportAbsolute')
Pose: Any = get_message(TURTLE + '/msg/Pose')

RATE_HZ = 20.0
# Longest wait for the answer of a service, s.
ANSWER_S = 10.0
ASK_AFTER_S = 7.0  # beta asks the release when alfa has had the turtle for this time
WALL_X = 9.3  # where the guard acts
# colour of the pen; start x, y, heading; steps of the figure: speed, turn, seconds
FIGURES: dict[str, tuple[tuple[int, int, int], tuple[float, ...], list[tuple[float, ...]]]] = {
    'alfa': ((255, 176, 0), (2.8, 3.6, 0.0), [(2.0, 1.571, 4.1)]),
    'beta': ((90, 220, 255), (7.2, 7.6, 0.0), [(2.0, 0.0, 1.0), (0.0, 1.571, 1.0)] * 4),
    'gamma': ((255, 110, 150), (6.6, 2.2, 0.785), [(2.0, 0.0, 0.8), (0.0, 1.571, 1.0),
                                                   (2.0, 0.0, 0.8), (0.0, -1.571, 1.0)] * 2),
}  # fmt: skip


GOALS = {'alfa': 'circle', 'beta': 'square', 'gamma': 'zigzag'}


class Agent(Node):
    """One client of the turtle."""

    def __init__(self, who: str, direct: bool) -> None:
        """Make the agent."""
        super().__init__('demo_' + who)
        self.who = who
        self.state: Any = None
        self.kinds: list[str] = []  # events of the timeline about this agent
        self.root = '' if direct else 'reservation/%s/' % who
        self.speed = self.create_publisher(Twist, self.root + 'cmd_vel', 1)
        self.create_subscription(
            ReservationState,
            'reservation/state',
            self._on_state,
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self.create_subscription(ReservationEvent, 'reservation/events', self._on_event, 100)

    def _on_state(self, message: Any) -> None:
        """Keep the last state of the reservation."""
        self.state = message

    def _on_event(self, message: Any) -> None:
        """Keep what is told about this agent."""
        if message.who == self.who:
            self.kinds.append(message.kind)

    def rest(self, seconds: float) -> None:
        """Let the time pass."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=max(0.0, end - time.monotonic()))

    def call(self, kind: Any, name: str, **fields: Any) -> Any:
        """Call a service and tell its answer."""
        client = self.create_client(kind, name)
        while not client.wait_for_service(timeout_sec=1.0):
            self.get_logger().info('waiting for %s' % name)
        future = client.call_async(kind.Request(**fields))
        rclpy.spin_until_future_complete(self, future, timeout_sec=ANSWER_S)
        if not future.done():
            raise TimeoutError('%s gave no answer in %.0f s' % (name, ANSWER_S))
        answer: Any = future.result()
        if hasattr(answer, 'message'):
            self.get_logger().info('%s: %s' % (name, answer.message))
        return answer

    def drive(self, speed: float, turn: float, seconds: float) -> None:
        """Send one speed for a time, at a fixed rate."""
        start = time.monotonic()
        for count in range(1, round(seconds * RATE_HZ) + 1):
            message = Twist()
            message.linear.x = speed
            message.angular.z = turn
            self.speed.publish(message)
            self.rest(start + count / RATE_HZ - time.monotonic())

    def draw(self) -> None:
        """Draw the figure of this agent."""
        self.go_to_start(FIGURES[self.who][1])
        for speed, turn, seconds in FIGURES[self.who][2]:
            self.drive(speed, turn, seconds)
        self.drive(0.0, 0.0, 0.2)

    def go_to_start(self, start: tuple[float, ...]) -> None:
        """Go to a place with the pen up, then put it down in the colour of this agent."""
        self.call(SetPen, self.root + 'set_pen', off=1)
        self.call(
            TeleportAbsolute, self.root + 'teleport_absolute',
            x=start[0], y=start[1], theta=start[2],
        )  # fmt: skip
        red, green, blue = FIGURES[self.who][0]
        self.call(SetPen, self.root + 'set_pen', r=red, g=green, b=blue, width=5)

    def ask(self, purpose: str, duration: float) -> int:
        """Ask the turtle for a time."""
        answer = self.call(
            RequestReservation, 'reservation/request',
            who=self.who, purpose=purpose, duration=duration, moves=True,
        )  # fmt: skip
        return int(answer.id)

    def act(self, name: str, number: int, text: str = '') -> None:
        """Do one of the acts of a reservation."""
        self.call(ReservationCommand, 'reservation/' + name, id=number, text=text)

    def turns(self) -> None:
        """Ask the turtle, try once out of turn, wait for the offer and draw."""
        number = self.ask('draw a figure', 30.0)
        self.rest(1.0)
        if not self._offered(number):
            self.drive(1.0, 0.0, 0.1)  # out of turn: it does not pass, and it is written
        while not self._offered(number):
            self.rest(0.1)
        self.act('take', number)
        self.draw()
        self.act('release', number, 'figure drawn')

    def time(self) -> None:
        """Declare a time: one who forgets is asked, and the time of one who is gone ends."""
        order = list(FIGURES)
        before = order[: order.index(self.who)]
        while before and not self._asked(before[-1]):
            self.rest(0.1)
        number = self.ask('draw a %s' % GOALS[self.who], 20.0 if self.who == 'alfa' else 12.0)
        asked, since = self.who != 'beta', time.monotonic()
        while not self._offered(number):
            self.rest(0.1)
            holder = self.state.holder.who if self.state else ''
            if holder != 'alfa' or self.state.status != ReservationState.ACTIVE:
                since = time.monotonic()
            elif not asked and time.monotonic() - since > ASK_AFTER_S:
                self.act('ask_release', number, 'the circle is done, may I?')
                asked = True
        self.act('take', number)
        self.draw()
        if self.who == 'alfa':
            while 'RELEASE_ASKED' not in self.kinds:
                self.rest(0.1)
            self.rest(1.0)
            self.act('answer', number, 'yes, I forgot')
        if self.who != 'beta':  # beta stops working here, and never releases
            self.act('release', number, 'figure drawn')

    def guard(self) -> None:
        """Drive into the wall; go on when the guard has finished."""
        number = self.ask('go to the wall', 60.0)
        while not self._offered(number):
            self.rest(0.1)
        self.act('take', number)
        self.go_to_start((1.5, 3.5, 0.0))
        while 'SUSPENDED' not in self.kinds:
            self.drive(2.0, 0.0, 0.1)
        while 'CLEARED' not in self.kinds:
            self.drive(2.0, 0.0, 0.1)  # it insists, and it does not pass
        self.rest(1.5)
        self.act('resume', number, 'I turn back')
        self.drive(1.5, 1.571, 2.0)
        self.drive(2.0, 0.0, 2.5)
        self.drive(0.0, 0.0, 0.2)
        self.act('release', number, 'back from the wall')

    def _asked(self, who: str) -> bool:
        """Return whether an agent has, or waits for, the turtle."""
        state = self.state
        return bool(state and who in [entry.who for entry in (state.holder, *state.queue)])

    def _offered(self, number: int) -> bool:
        """Return whether the turtle is offered to this reservation."""
        state = self.state
        return bool(
            state and state.status == ReservationState.OFFERED and state.holder.id == number
        )

    def host(self) -> None:
        """Open the session as the owner, and close it when everybody has finished."""
        self.call(SetSession, 'reservation/session', open=True, text='go, I am here')
        idle = 0
        while idle < 4:
            self.rest(1.0)
            busy = self.state is None or self.state.status or self.state.queue
            idle = 0 if busy else idle + 1
        self.call(SetSession, 'reservation/session', open=False, text='done, thank you')


class Guard(Node):
    """
    A program of the robot: it backs off from the wall.

    It writes on the commands of the turtle, as a bumper or a safety program does,
    and knows nothing of the reservation.
    """

    def __init__(self) -> None:
        """Make the guard."""
        super().__init__('demo_guard')
        self.speed = self.create_publisher(Twist, 'cmd_vel', 1)
        self.create_subscription(Pose, 'pose', self._on_pose, 10)
        self.create_timer(1.0 / RATE_HZ, self._step)
        self.until = 0.0

    def _on_pose(self, message: Any) -> None:
        """See the wall."""
        if message.x > WALL_X and time.monotonic() > self.until:
            self.get_logger().info('the wall: back off')
            self.until = time.monotonic() + 1.5

    def _step(self) -> None:
        """Back off for a while."""
        if time.monotonic() < self.until:
            message = Twist()
            message.linear.x = -1.2
            self.speed.publish(message)


def main(arguments: list[str] | None = None) -> None:
    """Run one agent to the end of its figure."""
    parser = argparse.ArgumentParser(prog='demo_agent')
    parser.add_argument('who', choices=[*FIGURES, 'owner', 'guard'])
    parser.add_argument('--direct', action='store_true', help='with no reservation')
    parser.add_argument('--story', choices=('turns', 'time', 'guard'), default='turns')
    words, others = parser.parse_known_args(sys.argv[1:] if arguments is None else arguments)
    rclpy.init(args=others)
    agent: Any = Guard() if words.who == 'guard' else Agent(words.who, words.direct)
    try:
        if words.who == 'guard':
            rclpy.spin(agent)
        elif words.who == 'owner':
            agent.host()
        elif words.direct:
            agent.draw()
        else:
            getattr(agent, words.story)()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
