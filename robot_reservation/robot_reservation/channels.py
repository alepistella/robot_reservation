# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
The commands of the robot: one exclusive channel with several users.

Each agent has the commands under its own name, `~/<who>/<command>`. This machine
sits between them and the robot: it passes on those of the holder and refuses the
others. It never holds what acts on the robot from below, which does not come
here: it sees it, and tells the rules.
"""

import collections
from functools import partial
from typing import Any
from typing import Callable

from rclpy.clock import Clock
from rclpy.clock import ClockType
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy
from rclpy.qos import QoSProfile
from rclpy.qos import ReliabilityPolicy
from rclpy.task import Future
from rosidl_runtime_py.utilities import get_message
from rosidl_runtime_py.utilities import get_service

from robot_reservation import states
from robot_reservation.machine import ErrorPolicy
from robot_reservation.machine import Say
from robot_reservation.machine import StateMachine
from robot_reservation.rules import Reservations
from robot_reservation.settings import Command
from robot_reservation.settings import holds
from robot_reservation.settings import Robot
from robot_reservation.settings import Watch

BUSY_S = 3.0  # a topic that tells `busy` and is silent for longer tells nothing
KEPT = 200  # commands passed on whose echo may still come back
STEADY = Clock(clock_type=ClockType.STEADY_TIME)  # not moved by who sets the time


def latched(depth: int) -> QoSProfile:
    """Return the profile of a topic that keeps its last messages for a late reader."""
    return QoSProfile(
        depth=depth,
        reliability=ReliabilityPolicy.RELIABLE,
        durability=DurabilityPolicy.TRANSIENT_LOCAL,
    )


def any_writer(depth: int) -> QoSProfile:
    """Return the profile that hears every publisher: a reliable reader misses some."""
    return QoSProfile(depth=depth, reliability=ReliabilityPolicy.BEST_EFFORT)


def check(robot: Robot) -> None:
    """Raise ValueError for a type or a field of the parameters that does not exist."""
    parts: list[tuple[Callable[[str], Any], Any]] = [
        (get_message, robot.topics),
        (get_service, robot.services),
        (get_message, robot.watches),
    ]
    for find, lines in parts:
        for line in lines:
            try:
                kind = find(line.kind)
                if isinstance(line, Watch):
                    holds(kind(), line)
            except (AttributeError, ImportError, ValueError) as error:
                raise ValueError('%s: %s' % (line, error)) from error


class Channels(StateMachine):
    """What stands between the agents and the commands of one robot."""

    NAMES = states.CHANNELS_NAMES
    TRANSITIONS = states.CHANNELS_TRANSITIONS

    def __init__(
        self,
        node: Node,
        robot: Robot,
        rules: Reservations,
        write: Callable[[str, str, str], None],
        group: Any,
        say: Say,
    ) -> None:
        """Make the channels."""
        super().__init__('channels', ErrorPolicy(), say)
        check(robot)
        self.names: list[str] = []  # who asked once
        self._node = node
        self._robot = robot
        self._rules = rules
        self._write = write  # a line of the timeline: kind, who, text
        self._group = group
        self._made: list[tuple[Callable[[Any], Any], Any]] = []  # to destroy, and how
        self._outputs: dict[str, Any] = {}
        self._clients: dict[str, Any] = {}
        self._mine: dict[str, collections.deque[Any]] = {}  # passed on, echo to come
        self._others: dict[str, float] = {}  # last command of another writer, by topic
        self._told: set[tuple[str, str]] = set()  # refusals already in the timeline
        self._under_way = 0  # services passed on, with the answer still to come
        self._last_answer = 0.0
        self._busy_heard: dict[str, float] = {}  # last message of a `busy` topic, by label
        self.handlers.update(
            {
                states.SERVICE_UNDER_WAY: self._state_service_under_way,
                states.WAIT_FOR_NEWS: self._state_wait_for_news,
            }
        )

    @property
    def settling(self) -> bool:
        """Return whether work asked by the last holder may still be under way."""
        return self.state != states.IDLE

    def open_for(self, who: str) -> None:
        """Open the topics and the services of a name, once."""
        if who in self.names:
            return
        self.names.append(who)
        if self.ready:
            self._open_channel(who)

    def forget_refusals(self) -> None:
        """Write the refusals again: something has changed since the last ones."""
        self._told.clear()

    # ---- states --------------------------------------------------------------------
    def free(self) -> None:
        """Close every topic and service."""
        made, self._made = self._made, []
        for destroy, thing in made:
            destroy(thing)
        self._outputs, self._clients, self._mine = {}, {}, {}

    def state_setup(self, now: float) -> None:
        """Open what goes to the robot, what it tells, and the channels of who asked."""
        for command in self._robot.topics:
            kind = get_message(command.kind)
            self._outputs[command.name] = self._keep(
                self._node.destroy_publisher, self._node.create_publisher(kind, command.name, 1)
            )
            self._mine[command.name] = collections.deque(maxlen=KEPT)
            self._listen(
                kind, command.name, partial(self._on_echo, command.name), any_writer(KEPT)
            )
        for command in self._robot.services:
            self._clients[command.name] = self._keep(
                self._node.destroy_client,
                self._node.create_client(
                    get_service(command.kind), command.name, callback_group=self._group
                ),
            )
        for watch in self._robot.watches:
            quality = latched(1) if watch.latched else any_writer(10)
            self._listen(
                get_message(watch.kind), watch.topic, partial(self._on_watch, watch), quality
            )
        for who in self.names:
            self._open_channel(who)
        self.change_machine_state(states.IDLE)

    def state_idle(self, now: float) -> None:
        """See when who acts from below has ended."""
        self.operational()
        self._look(now)

    def _state_service_under_way(self, now: float) -> None:
        """Wait for the answers of the robot."""
        self._look(now)
        if self._under_way == 0:
            self.change_machine_state(states.WAIT_FOR_NEWS)

    def _state_wait_for_news(self, now: float) -> None:
        """After a service, wait for the word of the topics that tell `busy`."""
        self._look(now)
        if all(
            heard >= self._last_answer or now - heard > BUSY_S
            for heard in self._busy_heard.values()
        ):
            self.change_machine_state(states.IDLE)

    def _look(self, now: float) -> None:
        """End the commands of other writers, and the words `busy`, that are too old."""
        for name, last in list(self._others.items()):
            if now - last > self._robot.writer_timeout:
                del self._others[name]
                self._rules.set_above(now, 'another writer of ' + name, False)
        for label, heard in self._busy_heard.items():
            if now - heard > BUSY_S:
                self._rules.set_above(now, label, False)

    # ---- the robot -----------------------------------------------------------------
    def _keep(self, destroy: Callable[[Any], Any], thing: Any) -> Any:
        """Remember what to destroy at the end."""
        self._made.append((destroy, thing))
        return thing

    def _listen(self, kind: Any, name: str, callback: Callable[[Any], None], quality: Any) -> None:
        """Read a topic."""
        made = self._node.create_subscription(
            kind, name, callback, quality, callback_group=self._group
        )
        self._keep(self._node.destroy_subscription, made)

    def _on_watch(self, watch: Watch, message: Any) -> None:
        """Take the news of a topic of the robot."""
        now = self._robot.clock()
        acting = holds(message, watch)
        if watch.effect == 'stop':
            self._rules.set_stop(now, acting)
            return
        if watch.effect == 'busy' and not watch.latched:
            self._busy_heard[watch.label] = now
        self._rules.set_above(now, watch.label, acting, watch.effect)

    def _on_echo(self, name: str, message: Any) -> None:
        """
        Recognise a command on a topic of the robot that was not passed on from here.

        Each command passed on comes back once: one more, or a different one, is
        of another writer.
        """
        mine = self._mine[name]
        if message in mine:
            while mine.popleft() != message:
                pass  # the ones before it were lost on the way
            return
        now = self._robot.clock()
        self._others[name] = now
        self._rules.set_above(now, 'another writer of ' + name, True)

    # ---- the agents ----------------------------------------------------------------
    def _open_channel(self, who: str) -> None:
        """Make the topics and the services of a name."""
        for command in self._robot.topics:
            topic = '~/%s/%s' % (who, command.name)
            self._listen(
                get_message(command.kind), topic, self._relay(who, command), any_writer(1)
            )
        for command in self._robot.services:
            made = self._node.create_service(
                get_service(command.kind),
                '~/%s/%s' % (who, command.name),
                self._proxy(who, command),
                callback_group=self._group,
            )
            self._keep(self._node.destroy_service, made)

    def _refused(self, who: str, command: Command) -> str | None:
        """Return why a command does not pass; write it once in the timeline."""
        if 'stop' in command.flags:
            return None  # the stop is free for everybody, at any moment
        cause = self._rules.refusal(who, 'moves' in command.flags)
        if 'stop_release' in command.flags and self._rules.has_robot(who):
            # the holder is told who can release the stop, not only that it is suspended
            cause = self._rules.stop_release_refusal() or cause
        if cause is not None and (who, command.name) not in self._told:
            self._told.add((who, command.name))
            self._write('REFUSED', who, '%s %s' % (command.name, cause))
        return cause

    def _relay(self, who: str, command: Command) -> Callable[[Any], None]:
        """Return the callback of a topic of a channel."""

        def pass_on(message: Any) -> None:
            """Publish the message if its sender has the robot."""
            if self._refused(who, command) is None:
                self._rules.acted(self._robot.clock(), who)
                self._mine[command.name].append(message)
                self._outputs[command.name].publish(message)

        return pass_on

    def _proxy(self, who: str, command: Command) -> Callable[[Any, Any], Any]:
        """Return the callback of a service of a channel."""

        async def pass_on(request: Any, response: Any) -> Any:
            """Call the service of the robot if the caller has it; refuse with the cause."""
            cause = self._refused(who, command)
            if cause is not None:
                return failed(response, cause)
            stops = bool(command.flags & {'stop', 'may_stop'})
            asked = self._robot.clock()
            self._rules.acted(asked, who)
            if stops:
                self._rules.own_stop(asked, who)
            answer = await self._pass_service(command.name, request)
            if stops and not getattr(answer, 'success', answer is not None):
                self._rules.no_own_stop(asked)
            words = 'no answer from the robot'
            if answer is not None:
                done = getattr(answer, 'success', None)
                text = str(getattr(answer, 'message', ''))
                words = ('' if done is None else 'done ' if done else 'refused ') + text
            self._write('CALLED', who, ('%s: %s' % (command.name, words)).rstrip(': '))
            return answer if answer is not None else failed(response, words)

        return pass_on

    async def _pass_service(self, name: str, request: Any) -> Any:
        """Call a service of the robot, in the state that holds the next offer."""
        self._under_way += 1
        if self.state in (states.IDLE, states.WAIT_FOR_NEWS):
            self._now = self._robot.clock()
            self.change_machine_state(states.SERVICE_UNDER_WAY)
        try:
            return await self._call(name, request)
        finally:
            self._under_way -= 1
            self._last_answer = self._robot.clock()

    async def _call(self, name: str, request: Any) -> Any:
        """Call a service of the robot; return None when no answer comes in time."""
        client = self._clients.get(name)
        if client is None or not client.service_is_ready():
            return None
        ready: Future = Future(executor=self._node.executor)
        pending = client.call_async(request)
        pending.add_done_callback(lambda _: None if ready.done() else ready.set_result(True))
        limit = self._node.create_timer(
            self._robot.service_timeout,
            lambda: None if ready.done() else ready.set_result(False),
            callback_group=self._group,
            clock=STEADY,
        )
        in_time = await ready
        self._node.destroy_timer(limit)
        if not in_time:
            client.remove_pending_request(pending)
            return None
        return pending.result()


def failed(response: Any, cause: str) -> Any:
    """Fill a response that did not come from the robot, where its type allows it."""
    if hasattr(response, 'success'):
        response.success = False
    if hasattr(response, 'message'):
        response.message = cause
    return response
