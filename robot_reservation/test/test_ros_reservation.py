# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
System tests of the node: the real process, and in the test a robot with little in it.

They need ROS 2 and the installed packages; they are skipped on a host with none.
"""

import json
import os
from pathlib import Path
import signal
import subprocess
import time
from typing import Any
from typing import Callable

import pytest

rclpy = pytest.importorskip('rclpy')

from geometry_msgs.msg import TwistStamped  # noqa: E402, I100
from rclpy.callback_groups import ReentrantCallbackGroup  # noqa: E402
from rclpy.executors import SingleThreadedExecutor  # noqa: E402
from rclpy.qos import DurabilityPolicy  # noqa: E402
from rclpy.qos import QoSProfile  # noqa: E402
from rclpy.qos import ReliabilityPolicy  # noqa: E402
from rclpy.task import Future  # noqa: E402
from rosbag2_interfaces.srv import IsPaused  # noqa: E402
from rosbag2_interfaces.srv import Record  # noqa: E402
from rosbag2_interfaces.srv import Resume  # noqa: E402
from rosbag2_interfaces.srv import Stop  # noqa: E402
from std_msgs.msg import Bool  # noqa: E402
from std_srvs.srv import SetBool  # noqa: E402
from std_srvs.srv import Trigger  # noqa: E402

from robot_reservation_interfaces.msg import ReservationEvent  # noqa: E402
from robot_reservation_interfaces.msg import ReservationState  # noqa: E402
from robot_reservation_interfaces.srv import AddNote  # noqa: E402
from robot_reservation_interfaces.srv import ExtendReservation  # noqa: E402
from robot_reservation_interfaces.srv import GetEvents  # noqa: E402
from robot_reservation_interfaces.srv import RequestReservation  # noqa: E402
from robot_reservation_interfaces.srv import ReservationCommand  # noqa: E402
from robot_reservation_interfaces.srv import SetSession  # noqa: E402

PARAMETERS = {
    'offer_time': 1.5,
    'warning_time': 1.0,
    'service_timeout': 1.0,
    'topics': ['geometry_msgs/msg/TwistStamped cmd_vel moves'],
    'services': [
        'std_srvs/srv/Trigger stop/request stop',
        'std_srvs/srv/Trigger stop/release stop_release',
        'std_srvs/srv/Trigger link/release may_stop',
        'std_srvs/srv/Trigger work',
        'std_srvs/srv/Trigger slow',
        'std_srvs/srv/Trigger missing',
    ],
    'watches': [
        'settings std_msgs/msg/Bool settings data true busy',
        'stop std_msgs/msg/Bool stop data true stop latched',
        'gamepad std_msgs/msg/Bool gamepad data true suspend latched',
    ],
}


def latched(depth: int = 1) -> QoSProfile:
    """Return the profile of a latched topic."""
    return QoSProfile(depth=depth, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class Robot:
    """A robot with a stop, a gamepad, a wheel command and three services; and the agents."""

    def __init__(self, namespace: str, tmp_path: Any, **changes: Any) -> None:
        """Make the robot."""
        self.namespace = namespace
        self.node = rclpy.create_node('robot', namespace=namespace)
        self.group = ReentrantCallbackGroup()
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)
        self.speeds: list[float] = []
        self.calls: list[str] = []
        self.states: list[ReservationState] = []
        self.events: list[ReservationEvent] = []
        self.slow: Any = None  # the slow service under way: its end, done or not
        self.stop = self.node.create_publisher(Bool, 'stop', latched())
        self.gamepad = self.node.create_publisher(Bool, 'gamepad', latched())
        self.stop.publish(Bool(data=False))
        self.gamepad.publish(Bool(data=False))
        self.settings = self.node.create_publisher(Bool, 'settings', 10)
        make = self.node.create_subscription
        heard = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        make(TwistStamped, 'cmd_vel', lambda m: self.speeds.append(m.twist.linear.x), heard)
        make(ReservationState, 'reservation/state', self.states.append, latched())
        make(ReservationEvent, 'reservation/events', self.events.append, latched(1000))
        for name in ('stop/request', 'stop/release', 'link/release', 'work', 'slow'):
            self.node.create_service(Trigger, name, self.serve(name), callback_group=self.group)
        self.file = tmp_path / 'parameters.json'
        self.file.write_text(json.dumps({'/**': {'ros__parameters': {**PARAMETERS, **changes}}}))
        self.process: Any = None
        self.killed = False
        self.start()

    def start(self) -> None:
        """Start the node as a process of its own."""
        command = ['ros2', 'run', 'robot_reservation', 'reservation_node', '--ros-args']
        command += ['-r', '__ns:=/' + self.namespace, '--params-file', str(self.file)]
        self.process = subprocess.Popen(command, start_new_session=True)  # noqa: S603
        self.states.clear()
        assert self.spin(15.0, lambda: bool(self.states))

    def halt(self, how: int = signal.SIGINT) -> None:
        """End the process."""
        self.killed = self.killed or how == signal.SIGKILL
        os.killpg(self.process.pid, how)
        self.process.wait(timeout=10)

    def close(self) -> None:
        """End everything; the node ends by itself when asked."""
        self.halt()
        self.executor.shutdown()
        self.node.destroy_node()

    def serve(self, name: str) -> Callable[[Any, Any], Any]:
        """Return the callback of a service of the robot."""

        async def callback(request: Any, response: Any) -> Any:
            """Note the call and answer as the service of that name does."""
            self.calls.append(name)
            response.success = True
            if name == 'slow':
                self.slow = Future(executor=self.executor)
                self.later(1.6, lambda: self.end_slow(True))
                response.success = bool(await self.slow)
            if name in ('stop/request', 'link/release', 'stop/release'):
                self.end_slow(False)  # the stop ends the work before it is told
                news = Bool(data=name != 'stop/release')
                self.later(0.2 if self.slow else 0.0, lambda: self.stop.publish(news))
            response.message = name + ' done'
            return response

        return callback

    def later(self, seconds: float, act: Callable[[], None]) -> None:
        """Do something after a while."""
        timer = self.node.create_timer(
            seconds, lambda: (timer.cancel(), act()), callback_group=self.group
        )

    def end_slow(self, done: bool) -> None:
        """End the slow service, if it is under way."""
        if self.slow is not None and not self.slow.done():
            self.slow.set_result(done)

    def spin(self, seconds: float, until: Callable[[], bool] = lambda: False) -> bool:
        """Let the time pass until something holds."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.executor.spin_once(timeout_sec=0.02)
            if until():
                return True
        return until()

    def call(self, kind: Any, name: str, /, **fields: Any) -> Any:
        """Call a service as an agent does."""
        client = self.node.create_client(kind, 'reservation/' + name, callback_group=self.group)
        try:
            assert self.spin(15.0, client.service_is_ready), name  # discovery on a busy runner
            return self.answer(client, kind.Request(**fields))
        finally:
            self.node.destroy_client(client)

    def answer(self, client: Any, request: Any) -> Any:
        """
        Send a request and return its answer.

        The services of a killed process stay on the network for a while: a request that
        finds only those is lost, and is sent again.
        """
        for _ in range(3 if self.killed else 1):
            future = client.call_async(request)
            if self.spin(5.0, future.done):
                return future.result()
        raise AssertionError('no answer from ' + client.srv_name)

    def ask(self, who: str, seconds: float = 60.0, moves: bool = False) -> int:
        """Ask a reservation; return its number."""
        answer = self.call(
            RequestReservation, 'request', who=who, purpose='test', duration=seconds, moves=moves
        )
        assert answer.success, answer.message
        return answer.id

    def act(self, name: str, number: int, text: str = '') -> Any:
        """Call one of the services with a number and a text."""
        return self.call(ReservationCommand, name, id=number, text=text)

    def hold(self, who: str, seconds: float = 60.0, moves: bool = False) -> int:
        """Ask and take the robot."""
        take = self.node.create_client(ReservationCommand, 'reservation/take')
        try:  # found before the offer starts to count
            assert self.spin(15.0, take.service_is_ready)
        finally:
            self.node.destroy_client(take)
        number = self.ask(who, seconds, moves)
        assert self.act('take', number).success
        return number

    def drive(self, who: str, speed: float, reliability: Any = ReliabilityPolicy.RELIABLE) -> bool:
        """Send commands on the channel of a name; return whether the robot got them."""
        topic = 'reservation/%s/cmd_vel' % who if who else 'cmd_vel'
        quality = QoSProfile(depth=1, reliability=reliability)
        publisher = self.node.create_publisher(TwistStamped, topic, quality)
        listeners = 1 if who else 2
        assert self.spin(5.0, lambda: publisher.get_subscription_count() >= listeners)
        self.speeds.clear()
        for _ in range(5):
            message = TwistStamped()
            message.header.stamp = self.node.get_clock().now().to_msg()
            message.twist.linear.x = speed
            publisher.publish(message)
            self.spin(0.05)
        self.spin(0.2)
        self.node.destroy_publisher(publisher)
        return speed in self.speeds

    def status(self, value: int) -> bool:
        """Wait for a status of the reservation."""
        return self.spin(5.0, lambda: bool(self.states) and self.states[-1].status == value)

    def told(self, kind: str, text: str = '') -> bool:
        """Wait for an event of the timeline."""
        return self.spin(10.0, lambda: any(e.kind == kind and text in e.text for e in self.events))


@pytest.fixture(scope='module', autouse=True)
def ros() -> Any:
    """Start and stop ROS for the module."""
    rclpy.init()
    yield
    rclpy.try_shutdown()


@pytest.fixture
def robot(request: pytest.FixtureRequest, tmp_path: Path) -> Any:
    """Return a robot with the node started, in a namespace of the test."""
    made = Robot('t_' + request.node.name.split('[')[0], tmp_path)
    yield made
    made.close()


@pytest.mark.req('RES-003', 'RES-030', 'RES-088')
def test_only_the_holder_passes_and_the_next_one_follows(robot: Any) -> None:
    """Commands and services of who has no turn do nothing and say why."""
    robot.call(SetSession, 'session', open=True, text='go')
    first = robot.hold('alfa', moves=True)
    second = robot.ask('beta', moves=True)
    assert robot.drive('alfa', 0.2)
    assert not robot.drive('beta', 0.3)
    assert robot.call(Trigger, 'alfa/work').message == 'work done'
    refused = robot.call(Trigger, 'beta/work')
    assert not refused.success
    assert 'alfa' in refused.message
    assert robot.calls == ['work']
    assert robot.act('release', first, 'all good').success
    assert robot.spin(5.0, lambda: robot.states[-1].holder.id == second)
    assert robot.act('take', second).success
    assert robot.drive('beta', 0.3)
    assert not robot.drive('alfa', 0.2)
    assert robot.told('CALLED', 'work: done work done')
    assert robot.told('REFUSED', 'cmd_vel')


@pytest.mark.req('RES-112', 'RES-113')
def test_the_holder_opens_the_session_itself(tmp_path: Path) -> None:
    """With the parameter who moves has the robot in its turn, and moves it from the opening."""
    robot = Robot('t_holder_opens', tmp_path, offer_before_session=True)
    try:
        robot.hold('alfa', moves=True)
        assert not robot.drive('alfa', 0.2)
        assert robot.told('REFUSED', 'no session is open')
        assert robot.call(SetSession, 'session', open=True, text='go').success
        assert robot.drive('alfa', 0.2)
    finally:
        robot.close()


@pytest.mark.req('RES-116')
@pytest.mark.parametrize('written', [True, False])
def test_a_recording_cut_by_a_restart_waits_to_be_asked_again(
    written: bool, tmp_path: Path
) -> None:
    """After the power goes, no file starts by itself: neither for one cut nor for none."""
    robot = Robot(
        't_cut_%s' % written,
        tmp_path,
        recorder='recorder',
        recording_directory='/tmp/bags',
        record_sessions=False,
        record_reservations=False,
        state_file=str(tmp_path / 'state.json'),
    )
    files: list[str] = []
    paused = [False]

    def record(message: Any, response: Any) -> Any:
        """Note the file asked and write it."""
        files.append(message.uri)
        paused[0] = False
        return response

    def is_paused(_: Any, response: Any) -> Any:
        """Tell whether the recorder writes."""
        response.paused = paused[0]
        return response

    def serve() -> None:
        """Start the recorder."""
        for kind, name in ((Stop, 'stop'), (Resume, 'resume')):
            robot.node.create_service(kind, 'recorder/' + name, lambda _, response: response)
        robot.node.create_service(Record, 'recorder/record', record)
        robot.node.create_service(IsPaused, 'recorder/is_paused', is_paused)

    client = robot.node.create_client(SetBool, 'reservation/record')

    def ask() -> bool:
        """Ask a recording."""
        assert robot.spin(5.0, client.service_is_ready)
        return bool(robot.answer(client, SetBool.Request(data=True)).success)

    try:
        if written:
            serve()
        assert ask()
        assert robot.spin(5.0, lambda: robot.states[-1].recording == written)
        robot.halt(signal.SIGKILL)
        paused[0] = True
        files.clear()
        robot.events.clear()
        robot.start()
        if not written:
            serve()
        assert robot.told('RECORDER', 'not started again')
        assert not robot.spin(3.0, lambda: bool(files) or robot.states[-1].recording)
        assert ask()
        assert robot.spin(8.0, lambda: len(files) == 1 and robot.states[-1].recording)
    finally:
        robot.close()


@pytest.mark.req('RES-118')
def test_no_recording_without_a_recorder(robot: Any) -> None:
    """A robot with no recorder says so, with the session closed and open."""
    client = robot.node.create_client(SetBool, 'reservation/record')
    assert robot.spin(5.0, client.service_is_ready)
    for is_open in (False, True):
        if is_open:
            robot.call(SetSession, 'session', open=True, text='go')
        answer = robot.answer(client, SetBool.Request(data=True))
        assert not answer.success
        assert 'no recorder' in answer.message


@pytest.mark.req('RES-117')
@pytest.mark.parametrize('ended', [True, False])
def test_a_recording_asked_before_the_recorder_is_back(ended: bool, tmp_path: Path) -> None:
    """After a restart that cut a file, who asks again gets one when the recorder comes."""
    robot = Robot(
        't_anew_%s' % ended,
        tmp_path,
        recorder='recorder',
        recording_directory='/tmp/bags',
        record_sessions=False,
        record_reservations=False,
        state_file=str(tmp_path / 'state.json'),
    )
    files: list[str] = []

    def record(message: Any, response: Any) -> Any:
        """Note the file asked."""
        files.append(message.uri)
        return response

    def is_paused(_: Any, response: Any) -> Any:
        """Tell that nothing is written before a file is asked."""
        response.paused = not files
        return response

    def serve() -> list[Any]:
        """Start the recorder."""
        make = robot.node.create_service
        return [
            make(Stop, 'recorder/stop', lambda _, response: response),
            make(Resume, 'recorder/resume', lambda _, response: response),
            make(Record, 'recorder/record', record),
            make(IsPaused, 'recorder/is_paused', is_paused),
        ]

    client = robot.node.create_client(SetBool, 'reservation/record')

    def ask(data: bool) -> bool:
        """Ask the start or the end of a recording."""
        assert robot.spin(5.0, client.service_is_ready)
        return bool(robot.answer(client, SetBool.Request(data=data)).success)

    try:
        recorder = serve()
        assert ask(True)
        assert robot.told('RECORDER', 'recording /tmp/bags')
        robot.spin(1.0)  # the name of the file is saved after it is told
        robot.halt(signal.SIGKILL)
        for service in recorder:
            robot.node.destroy_service(service)
        files.clear()
        robot.start()
        assert robot.told('RECORDER', 'NOT RECORDING')
        robot.events.clear()
        assert not ended or ask(False)
        assert ask(True)
        assert robot.told('RECORDER', 'NOT RECORDING')  # who asks now is told as well
        serve()
        assert robot.spin(15.0, lambda: len(files) == 1 and robot.states[-1].recording)
        assert not any('not started again' in event.text for event in robot.events)
    finally:
        robot.close()


@pytest.mark.req('RES-115')
def test_a_session_with_no_file(tmp_path: Path) -> None:
    """With the parameters false the recorder that is not there holds nobody, session or not."""
    robot = Robot(
        't_no_file',
        tmp_path,
        recorder='recorder',
        recording_directory='/tmp/bags',
        record_sessions=False,
        record_reservations=False,
    )
    try:
        assert robot.call(SetSession, 'session', open=True, text='go').success
        number = robot.ask('alfa', moves=True)
        assert robot.act('take', number).message == 'yours'
        assert robot.drive('alfa', 0.2)
        assert not robot.states[-1].recording
        assert not [event for event in robot.events if event.kind == 'RECORDER']
    finally:
        robot.close()


@pytest.mark.req('RES-031')
def test_robot_held_still(robot: Any) -> None:
    """A reservation with no motion passes services and no velocity."""
    robot.hold('alfa')
    assert not robot.drive('alfa', 0.2)
    assert robot.call(Trigger, 'alfa/work').success


@pytest.mark.req('RES-030', 'RES-040')
def test_best_effort_writers_are_heard(robot: Any) -> None:
    """The quality of service of who writes changes nothing."""
    robot.call(SetSession, 'session', open=True, text='go')
    robot.hold('alfa', moves=True)
    assert robot.drive('alfa', 0.2, ReliabilityPolicy.BEST_EFFORT)
    assert robot.states[-1].status == ReservationState.ACTIVE
    assert robot.drive('', 0.5, ReliabilityPolicy.BEST_EFFORT)
    assert robot.status(ReservationState.SUSPENDED)


@pytest.mark.req('RES-040', 'RES-041', 'RES-089')
def test_another_writer_passes_and_suspends(robot: Any) -> None:
    """A program of the robot is never held; the holder goes on when it says so."""
    robot.call(SetSession, 'session', open=True, text='go')
    number = robot.hold('alfa', moves=True)
    assert robot.drive('alfa', 0.2)
    assert robot.drive('', 0.5)
    assert robot.status(ReservationState.SUSPENDED)
    assert not robot.drive('alfa', 0.2)
    assert robot.spin(5.0, lambda: not robot.states[-1].above)
    assert not robot.drive('alfa', 0.2)
    assert robot.act('resume', number).success
    assert robot.drive('alfa', 0.2)


@pytest.mark.req('RES-089')
def test_gamepad_suspends(robot: Any) -> None:
    """A watched field suspends the holder."""
    robot.hold('alfa')
    robot.gamepad.publish(Bool(data=True))
    assert robot.status(ReservationState.SUSPENDED)
    assert 'gamepad' in robot.call(Trigger, 'alfa/work').message


@pytest.mark.req('RES-043', 'RES-091')
def test_own_stop_and_stop_from_above(robot: Any) -> None:
    """The holder releases its own stop and not the one set from above."""
    number = robot.hold('alfa')
    assert robot.call(Trigger, 'alfa/stop/request').success
    robot.spin(0.5)
    assert robot.states[-1].status == ReservationState.ACTIVE
    assert robot.call(Trigger, 'alfa/stop/release').success
    robot.spin(0.5)
    robot.stop.publish(Bool(data=True))
    assert robot.status(ReservationState.SUSPENDED)
    robot.calls.clear()
    refused = robot.call(Trigger, 'alfa/stop/release')
    assert not refused.success
    assert 'allow_stop_release' in refused.message  # who can release it, and how
    assert robot.calls == []
    assert robot.act('allow_stop_release', number, 'he says yes').success
    assert robot.act('resume', number).success
    assert robot.call(Trigger, 'alfa/stop/release').success


@pytest.mark.req('RES-042')
def test_stop_is_free_on_every_channel(robot: Any) -> None:
    """Who waits stops the robot, and it is a stop from above for the holder."""
    robot.hold('alfa')
    robot.spin(0.5)  # the node reads that the stop is not set
    robot.ask('beta')
    assert robot.call(Trigger, 'beta/stop/request').success
    assert robot.status(ReservationState.SUSPENDED)
    assert not robot.call(Trigger, 'alfa/stop/release').success
    assert robot.call(Trigger, 'alfa/stop/request').success


@pytest.mark.req('RES-043')
def test_stop_that_follows_a_command_is_of_the_holder(robot: Any) -> None:
    """A command that may stop the robot does not lock out who asked it."""
    robot.hold('alfa')
    assert robot.call(Trigger, 'alfa/link/release').success
    robot.spin(0.5)
    assert robot.states[-1].status == ReservationState.ACTIVE
    assert robot.call(Trigger, 'alfa/stop/release').success


@pytest.mark.req('RES-043')
def test_work_ended_by_the_own_stop(robot: Any) -> None:
    """What fails because of the stop does not make it a stop from above."""
    robot.hold('alfa')
    robot.spin(0.5)
    work = robot.node.create_client(Trigger, 'reservation/alfa/slow', callback_group=robot.group)
    assert robot.spin(5.0, work.service_is_ready)
    future = work.call_async(Trigger.Request())
    assert robot.spin(5.0, lambda: 'slow' in robot.calls)
    assert robot.call(Trigger, 'alfa/stop/request').success
    assert robot.spin(5.0, future.done)
    assert not future.result().success
    robot.spin(1.0)
    assert robot.states[-1].status == ReservationState.ACTIVE
    assert robot.call(Trigger, 'alfa/stop/release').success


@pytest.mark.req('RES-005')
def test_no_offer_while_a_service_is_under_way(robot: Any) -> None:
    """Who released has left work behind: the next one waits for its end."""
    number = robot.hold('alfa')
    robot.ask('beta')
    work = robot.node.create_client(Trigger, 'reservation/alfa/slow', callback_group=robot.group)
    assert robot.spin(5.0, work.service_is_ready)
    work.call_async(Trigger.Request())
    assert robot.spin(5.0, lambda: 'slow' in robot.calls)
    assert robot.act('release', number, 'done').success
    assert robot.status(ReservationState.OFFERED)
    # the state may arrive before the event of the same change: wait for the second offer
    assert robot.spin(5.0, lambda: [e.kind for e in robot.events].count('OFFERED') == 2)
    kinds = [event.kind for event in robot.events]
    assert kinds.index('CALLED') < len(kinds) - 1 - kinds[::-1].index('OFFERED')


@pytest.mark.req('RES-005')
def test_busy_holds_the_offers_and_its_silence_does_not(robot: Any) -> None:
    """The next one waits for the end of the work, or of the news about it."""
    robot.settings.publish(Bool(data=True))
    assert robot.told('ABOVE', 'settings acts')
    robot.ask('alfa')
    robot.spin(1.0)
    assert robot.states[-1].status == ReservationState.FREE
    assert robot.told('ABOVE', 'settings ended')
    assert robot.status(ReservationState.OFFERED)


@pytest.mark.req('RES-050', 'RES-092')
def test_events_after_one(robot: Any) -> None:
    """A late reader gets all that it has not read; after a restart, everything."""
    robot.hold('alfa')
    events = robot.call(GetEvents, 'get_events', after=0).events
    assert [event.kind for event in events] == ['ASKED', 'OFFERED', 'TAKEN']
    later = robot.call(GetEvents, 'get_events', after=events[1].sequence).events
    assert [event.kind for event in later] == ['TAKEN']
    assert not robot.call(GetEvents, 'get_events', after=events[-1].sequence).events
    assert len(robot.call(GetEvents, 'get_events', after=9999).events) == 3


@pytest.mark.req('RES-010', 'RES-011', 'RES-012')
def test_time_warning_and_end(robot: Any) -> None:
    """The time ends by itself; more time moves the end."""
    number = robot.hold('alfa', 2.0)
    assert robot.told('WARNED')
    assert robot.call(ExtendReservation, 'extend', id=number, duration=1.0).success
    assert robot.told('EXPIRED')
    assert robot.status(ReservationState.FREE)
    assert not robot.call(Trigger, 'alfa/work').success


@pytest.mark.req('RES-011', 'RES-032')
def test_a_ros_clock_that_stands_still(tmp_path: Path) -> None:
    """The time of the reservations is not the clock of the robot, which may be moved."""
    robot = Robot('t_clock', tmp_path, use_sim_time=True)
    try:
        robot.hold('alfa', 2.0)
        assert 'no answer' in robot.call(Trigger, 'alfa/slow').message
        assert robot.told('EXPIRED')
    finally:
        robot.close()


@pytest.mark.parametrize(
    ('changes', 'cause'),
    [
        ({'topics': ['geometry_msgs/msg/TwistStamped /cmd_vel moves']}, 'slash'),
        ({'services': ['std_srvs/srv/Triger work']}, 'Triger'),
        ({'watches': ['stop std_msgs/msg/Bool stop dta true stop']}, 'dta'),
    ],
)
@pytest.mark.req('RES-097')
def test_wrong_parameters_end_the_start(
    changes: dict[str, list[str]], cause: str, tmp_path: Path
) -> None:
    """The node does not start with a line that would end it later, and says which."""
    file = tmp_path / 'wrong.json'
    file.write_text(json.dumps({'/**': {'ros__parameters': {**PARAMETERS, **changes}}}))
    command = ['ros2', 'run', 'robot_reservation', 'reservation_node', '--ros-args']
    command += ['--params-file', str(file)]
    ended = subprocess.run(command, capture_output=True, text=True, timeout=20)  # noqa: S603
    assert ended.returncode != 0
    assert 'ValueError' in ended.stderr
    assert cause in ended.stderr


@pytest.mark.req('RES-080')
def test_numbers_and_empty_lists(tmp_path: Path) -> None:
    """A whole number is a time, and an empty list is no command."""
    robot = Robot('t_numbers', tmp_path, offer_time=2, watches=[])
    try:
        robot.hold('alfa')
    finally:
        robot.close()


@pytest.mark.req('RES-085')
def test_offer_not_taken(robot: Any) -> None:
    """Who does not answer loses the turn."""
    robot.ask('alfa')
    second = robot.ask('beta')
    assert robot.told('NOT_TAKEN')
    assert robot.spin(5.0, lambda: robot.states[-1].holder.id == second)


@pytest.mark.req('RES-032')
def test_service_missing_and_too_slow(robot: Any) -> None:
    """A service with no answer is a refusal, and the node goes on."""
    robot.hold('alfa')
    assert 'no answer' in robot.call(Trigger, 'alfa/missing').message
    assert 'no answer' in robot.call(Trigger, 'alfa/slow').message
    assert robot.call(Trigger, 'alfa/work').success


@pytest.mark.req('RES-051', 'RES-013', 'RES-021')
def test_notes_and_requests_of_release(robot: Any) -> None:
    """What the agents say is in the timeline."""
    first = robot.hold('alfa')
    second = robot.ask('beta')
    assert robot.call(AddNote, 'note', id=first, kind='STEP', text='run 1').success
    assert robot.act('ask_release', second, 'one minute only').success
    assert robot.told('RELEASE_ASKED', 'beta: one minute only')
    assert robot.act('answer', first, 'two more minutes').success
    assert robot.act('end', first, 'I need it').success
    kinds = [event.kind for event in robot.events]
    assert kinds[:4] == ['ASKED', 'OFFERED', 'TAKEN', 'ASKED']
    assert robot.told('ENDED')


@pytest.mark.req('RES-070')
def test_each_robot_has_its_queue(robot: Any, tmp_path: Path) -> None:
    """Two robots of a fleet: the same agent holds both, and one does not wait for the other."""
    second_path = tmp_path / 'second'
    second_path.mkdir()
    second = Robot('t_second', second_path)
    try:
        robot.hold('alfa')
        number = second.hold('beta')
        assert second.ask('alfa')
        robot.spin(0.3)
        assert robot.states[-1].holder.who == 'alfa'
        assert not robot.states[-1].queue
        assert second.states[-1].holder.who == 'beta'
        assert robot.call(Trigger, 'alfa/work').success
        assert robot.calls == ['work']
        assert second.calls == []
        assert second.act('release', number, 'done').success
        assert second.spin(5.0, lambda: second.states[-1].holder.who == 'alfa')
    finally:
        second.close()


@pytest.mark.req('RES-060')
def test_restart_goes_on(request: pytest.FixtureRequest, tmp_path: Path) -> None:
    """After a kill the holder still has the robot, with its channel."""
    state = tmp_path / 'state.json'
    robot = Robot('t_restart', tmp_path, state_file=str(state))
    try:
        number = robot.hold('alfa')
        robot.ask('beta')
        robot.halt(signal.SIGKILL)
        robot.start()
        robot.spin(1.0)  # the services of the killed process leave the network
        assert robot.states[-1].holder.id == number
        assert robot.states[-1].status == ReservationState.ACTIVE
        assert len(robot.states[-1].queue) == 1
        assert robot.call(Trigger, 'alfa/work').success
        robot.halt()
        state.write_text('{')
        robot.start()
        assert robot.states[-1].status == ReservationState.FREE
    finally:
        robot.close()


@pytest.mark.req('RES-052', 'RES-053', 'RES-094')
def test_recorder_starts_and_stops_with_the_session(
    request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    """The recorder gets stop, resume, record at the start and stop at the end."""
    robot = Robot(
        't_recorder',
        tmp_path,
        recorder='recorder',
        recording_directory='/tmp/bags',
        state_file=str(tmp_path / 'state.json'),
    )
    asked: list[str] = []
    paused = [False]

    def record(message: Any, response: Any) -> Any:
        """Note the file asked and answer that it is recorded."""
        asked.append(message.uri)
        paused[0] = False
        response.return_code = 0
        return response

    def told(name: str) -> Callable[[Any, Any], Any]:
        """Return a callback that notes the name of the service called."""
        return lambda message, response: (asked.append(name), response)[1]

    try:
        number = robot.ask('alfa')
        assert robot.told('RECORDER', 'NOT RECORDING')
        assert robot.status(ReservationState.OFFERED)
        assert 'NOT RECORDED' in robot.act('take', number).message
        robot.node.create_service(Stop, 'recorder/stop', told('stop'))
        robot.node.create_service(Record, 'recorder/record', record)
        robot.node.create_service(Resume, 'recorder/resume', told('resume'))
        robot.node.create_service(
            IsPaused,
            'recorder/is_paused',
            lambda _, response: (setattr(response, 'paused', paused[0]), response)[1],
        )
        assert robot.spin(12.0, lambda: len(asked) >= 3)
        assert asked[:2] == ['stop', 'resume']
        assert robot.spin(5.0, lambda: robot.states[-1].recording)
        assert asked[2].startswith('/tmp/bags/')
        assert robot.act('release', number, 'done').success
        assert robot.spin(5.0, lambda: asked[3:] == ['stop'])
        assert robot.spin(5.0, lambda: not robot.states[-1].recording)
        number = robot.ask('beta')
        assert robot.status(ReservationState.OFFERED)
        assert robot.states[-1].recording
        assert robot.act('take', number).message == 'yours'
        robot.halt(signal.SIGKILL)
        asked.clear()
        robot.start()
        assert robot.told('RECORDER', 'still recording')
        assert robot.spin(5.0, lambda: robot.states[-1].recording)
        assert asked == []
        # started again beside the node: it is in pause and has no file
        paused[0] = True
        assert robot.told('RECORDER', 'INTERRUPTED')
        # the state may still tell the file of before: wait for what is asked of the recorder
        assert robot.spin(5.0, lambda: asked[:2] == ['stop', 'resume'])
        assert robot.spin(5.0, lambda: robot.states[-1].recording)
    finally:
        robot.close()


@pytest.mark.req('RES-099', 'RES-100', 'RES-060')
def test_recording_on_request_with_nobody_and_beside_a_holder(tmp_path: Path) -> None:
    """The file starts on request and only so, goes on after a restart, and ends on request."""
    robot = Robot(
        't_on_request',
        tmp_path,
        recorder='recorder',
        recording_directory='/tmp/bags',
        record_reservations=False,
        state_file=str(tmp_path / 'state.json'),
    )
    asked: list[str] = []

    def record(message: Any, response: Any) -> Any:
        """Note the file asked and answer that it is recorded."""
        asked.append(message.uri)
        response.return_code = 0
        return response

    def told(name: str) -> Callable[[Any, Any], Any]:
        """Return a callback that notes the name of the service called."""
        return lambda message, response: (asked.append(name), response)[1]

    record_service = robot.node.create_client(SetBool, 'reservation/record')

    def ask(wanted: bool) -> Any:
        """Ask the start or the end of a recording."""
        assert robot.spin(5.0, record_service.service_is_ready)
        return robot.answer(record_service, SetBool.Request(data=wanted))

    try:
        robot.node.create_service(Stop, 'recorder/stop', told('stop'))
        robot.node.create_service(Record, 'recorder/record', record)
        robot.node.create_service(Resume, 'recorder/resume', told('resume'))
        robot.node.create_service(IsPaused, 'recorder/is_paused', lambda _, response: response)
        number = robot.ask('alfa')
        assert robot.status(ReservationState.OFFERED)
        assert robot.act('take', number).message == 'yours'
        assert asked == [] and not robot.states[-1].recording
        assert ask(True).success
        assert robot.spin(5.0, lambda: robot.states[-1].recording)
        assert asked[:2] == ['stop', 'resume'] and asked[2].startswith('/tmp/bags/')
        assert not ask(True).success
        assert robot.act('release', number, 'done').success
        robot.halt(signal.SIGKILL)
        asked.clear()
        robot.start()
        assert robot.spin(5.0, lambda: robot.states[-1].recording)
        assert asked == []
        assert ask(False).success
        assert robot.spin(5.0, lambda: asked == ['stop'] and not robot.states[-1].recording)
        assert not ask(False).success
    finally:
        robot.close()
