# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Node `reservation`: the exclusive use of a robot, for agents that test it in parallel.

Everybody reads the robot. Who wants to act on it, or needs it still, reserves
it: the commands sent on the channel `~/<who>/...` pass only for the holder.
What acts on the robot from below (its own programs, a gamepad, the stop) does
not go through this node: the node sees it and suspends the holder.

The node is the ticker of three state machines, `Reservations`, `Channels` and
`Recorder`, and their face on ROS. Not a managed node: it must answer also while
the nodes of the robot are down. One node for each robot, in its namespace.

Topics
    ~/state     who has the robot and who waits, latched
    ~/events    the timeline, latched, the last 1000
Services
    ~/request ~/take ~/release ~/extend ~/ask_release ~/answer ~/resume ~/note
    ~/session ~/end ~/allow_stop_release ~/get_events ~/record
Channel of each name that asked once
    ~/<who>/<name of the command>    topics and services listed in the parameters
"""

import collections
from pathlib import Path
import time
from typing import Any
from typing import Callable

from builtin_interfaces.msg import Duration
from builtin_interfaces.msg import Time
from rcl_interfaces.msg import ParameterDescriptor
import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_srvs.srv import SetBool

from robot_reservation.channels import Channels
from robot_reservation.channels import latched
from robot_reservation.channels import STEADY
from robot_reservation.recorder import Recorder
from robot_reservation.rules import Answer
from robot_reservation.rules import Entry
from robot_reservation.rules import Limits
from robot_reservation.rules import Reservations
from robot_reservation.settings import commands
from robot_reservation.settings import Robot
from robot_reservation.settings import watches
from robot_reservation.store import load
from robot_reservation.store import save
from robot_reservation_interfaces.msg import Reservation
from robot_reservation_interfaces.msg import ReservationEvent
from robot_reservation_interfaces.msg import ReservationState
from robot_reservation_interfaces.srv import AddNote
from robot_reservation_interfaces.srv import ExtendReservation
from robot_reservation_interfaces.srv import GetEvents
from robot_reservation_interfaces.srv import RequestReservation
from robot_reservation_interfaces.srv import ReservationCommand
from robot_reservation_interfaces.srv import SetSession

STEP_S = 0.1
KEPT_EVENTS = 1000
ACTS = ('take', 'release', 'ask_release', 'answer', 'resume', 'end', 'allow_stop_release')
OWN_NAMES = (
    *ACTS,
    'state',
    'events',
    'request',
    'extend',
    'note',
    'session',
    'get_events',
    'record',
)


def time_message(seconds: float) -> Time:
    """Return a time in seconds as a message."""
    whole = int(seconds)
    return Time(sec=whole, nanosec=int((seconds - whole) * 1.0e9))


def fill(response: Any, answer: Answer) -> Any:
    """Copy an answer of the rules into a response."""
    response.success = answer.success
    response.message = answer.message
    return response


class ReservationNode(Node):
    """ROS face of the rules of the reservation."""

    def __init__(self, **arguments: Any) -> None:
        """Make the reservation node."""
        super().__init__('reservation', **arguments)
        limits = Limits(
            offer=float(self._value('offer_time', 15.0)),
            warning=float(self._value('warning_time', 60.0)),
            maximum=float(self._value('maximum_time', 7200.0)),
            idle=float(self._value('idle_time', 300.0)),
        )
        robot = Robot(
            topics=commands(self._value('topics', [''])),
            services=commands(self._value('services', [''])),
            watches=watches(self._value('watches', [''])),
            service_timeout=float(self._value('service_timeout', 10.0)),
            writer_timeout=float(self._value('writer_timeout', 0.5)),
            clock=time.monotonic,
        )
        state_file = str(self._value('state_file', ''))
        self._file = Path(state_file).expanduser() if state_file else None

        # Reentrant: a service passed on waits for its answer while the rest goes on.
        # The executor has one thread, so no data needs a lock.
        self._group = ReentrantCallbackGroup()
        self.rules = Reservations(limits, OWN_NAMES, self._log)
        self.rules.record_sessions = bool(self._value('record_sessions', True))
        self.rules.record_reservations = bool(self._value('record_reservations', True))
        self.rules.offer_before_session = bool(self._value('offer_before_session', False))
        self._channels = Channels(self, robot, self.rules, self._write, self._group, self._log)
        self._recorder = Recorder(
            self,
            str(self._value('recorder', '')),
            str(self._value('recording_directory', '')),
            self._group,
            self._log,
        )
        self._state_topic = self.create_publisher(ReservationState, '~/state', latched(1))
        self._events_topic = self.create_publisher(
            ReservationEvent, '~/events', latched(KEPT_EVENTS)
        )
        self._events: collections.deque[ReservationEvent] = collections.deque(maxlen=KEPT_EVENTS)
        self._sequence = 0
        self._desk: list[Any] = []  # services of the reservation, open when the rules are ready
        self._restore()
        self.create_timer(STEP_S, self._step, callback_group=self._group, clock=STEADY)

    def _log(self, text: str, error: bool) -> None:
        """Write a line of a machine in the log of the node."""
        if error:
            self.get_logger().error(text)
        else:
            self.get_logger().debug(text)

    def _value(self, name: str, default: Any) -> Any:
        """Declare a parameter and return its value: 20 is as good as 20.0, [] as ['']."""
        any_type = ParameterDescriptor(dynamic_typing=True)
        value = self.declare_parameter(name, default, any_type).value
        return default if value is None else value

    def _now(self) -> float:
        """Return the time of the rules, on a clock that never goes back."""
        return time.monotonic()

    def _stamp(self, moment: float) -> Time:
        """
        Return a time of the rules on the clock of the robot, as it is now.

        The clock of a robot may be corrected while it works: the stamps follow it,
        as those of its data do, and the declared times do not feel it.
        """
        if not moment:
            return Time()
        now = self.get_clock().now().nanoseconds * 1.0e-9
        return time_message(max(0.0, moment - self._now() + now))

    # ---- the desk -------------------------------------------------------------------
    def _open_desk(self) -> None:
        """Open the services of the reservation."""

        def serve(kind: Any, name: str, callback: Callable[[Any, Any], Any]) -> None:
            """Open one service of the reservation."""
            made = self.create_service(kind, '~/' + name, callback, callback_group=self._group)
            self._desk.append(made)

        serve(RequestReservation, 'request', self._on_request)
        serve(ExtendReservation, 'extend', self._on_extend)
        serve(AddNote, 'note', self._on_note)
        serve(SetSession, 'session', self._on_session)
        serve(SetBool, 'record', self._on_record)
        serve(GetEvents, 'get_events', self._on_get_events)
        for name in ACTS:
            serve(ReservationCommand, name, self._act(name))

    def _on_request(self, request: Any, response: Any) -> Any:
        """Put a request in the queue and open its channel."""
        self._hold_offers()
        answer = self.rules.request(
            self._now(), request.who, request.purpose, request.duration, request.moves
        )
        if answer.success:
            self._channels.open_for(request.who)
            response.id = answer.number
            response.position = answer.position
            response.expected_start = self._stamp(answer.expected_start)
        self._tell()
        return fill(response, answer)

    def _on_extend(self, request: Any, response: Any) -> Any:
        """Give more time to the holder."""
        answer = self.rules.extend(self._now(), request.id, request.duration)
        self._tell()
        return fill(response, answer)

    def _on_note(self, request: Any, response: Any) -> Any:
        """Write a line of the timeline."""
        answer = self.rules.note(self._now(), request.id, request.kind, request.text)
        self._tell()
        return fill(response, answer)

    def _on_session(self, request: Any, response: Any) -> Any:
        """Open or close the session of the owner."""
        answer = self.rules.set_session(self._now(), request.open, request.text)
        self._tell()
        return fill(response, answer)

    def _on_record(self, request: Any, response: Any) -> Any:
        """Start or end a recording that needs no reservation."""
        if request.data and not self._recorder.recorder:
            return fill(response, Answer(False, 'no recorder is named in the parameters'))
        answer = self.rules.set_recording(self._now(), request.data)
        # Now and not at the next tick: an end and a start may come between two.
        self._recorder.wanted = self.rules.recording_wanted
        if answer.success and request.data:
            self._recorder.failure_told = False  # also when one of before a restart was wanted
        self._save()
        return fill(response, answer)

    def _on_get_events(self, request: Any, response: Any) -> Any:
        """Return the events after one, all of them if it is of before a restart."""
        after = request.after if request.after <= self._sequence else 0
        response.events = [event for event in self._events if event.sequence > after]
        return response

    def _act(self, name: str) -> Callable[[Any, Any], Any]:
        """Return the callback of a service that takes a number and a text."""

        def act(request: Any, response: Any) -> Any:
            """Answer one act of an agent or of the owner."""
            if name == 'take':
                answer = self.rules.take(self._now(), request.id)
                missing = self._recorder.recorder and not self._recorder.recording
                if answer.success and missing and self.rules.recording_wanted:
                    answer.message += '; NOT RECORDED: the recorder does not work'
            else:
                answer = getattr(self.rules, name)(self._now(), request.id, request.text)
            self._tell()
            return fill(response, answer)

        return act

    # ---- time, timeline, file -------------------------------------------------------
    def _step(self) -> None:
        """Tick the machines, and open the desk when the reservations are there."""
        now = self._now()
        if self.rules.ready:
            for entry in self._entries():
                self._channels.open_for(entry.who)
            self._channels.loop_manager(now)
            self._forget_a_cut_recording()
        self._recorder.wanted = self.rules.recording_wanted
        self._recorder.label = self._label()
        self._recorder.loop_manager(now)
        for news in self._recorder.take_news():
            self._write('RECORDER', '', news)
            self._save()
        self._hold_offers()
        self.rules.loop_manager(now)
        self._tell()
        if not self._desk and self.rules.ready and self._channels.ready:
            self._open_desk()
            self._publish_state()

    def _forget_a_cut_recording(self) -> None:
        """After a restart, keep the recording that was asked only if it is still written."""
        if not self.rules.recording_of_before or self._recorder.looking:
            return
        self.rules.recording_of_before = False
        if not self._recorder.in_course:
            self.rules.recording_asked = False
            self._write('RECORDER', '', 'the recording that was asked is not started again')
            self._save()

    def _hold_offers(self) -> None:
        """Offer the robot only with the last work ended and the recorder at its place."""
        # With the reservations recorded, also before the first one asks for a file.
        records = self.rules.record_reservations or self.rules.recording_wanted
        self.rules.hold_offers = self._channels.settling or (records and self._recorder.settling)

    def _label(self) -> str:
        """Return the name of the next recording."""
        return time.strftime('%Y%m%d_%H%M%S', time.gmtime(self._stamp(self._now()).sec))

    def _write(self, kind: str, who: str, text: str) -> None:
        """Publish an event that is not of the rules, after those that came before."""
        self._tell()
        entry = next((e for e in self._entries() if e.who == who), None)
        self._publish_event(self._now(), kind, entry.number if entry else 0, who, text)
        self._publish_state()

    def _tell(self) -> None:
        """Publish the new events, then the state, and save."""
        events = self.rules.take_events()
        if not events:
            return
        self._channels.forget_refusals()
        self._save()
        for event in events:
            self._publish_event(event.time, event.kind, event.number, event.who, event.text)
        self._publish_state()

    def _publish_event(self, when: float, kind: str, number: int, who: str, text: str) -> None:
        """Publish one line of the timeline and log it."""
        self._sequence += 1
        event = ReservationEvent(sequence=self._sequence, stamp=self._stamp(when))
        event.kind, event.id, event.who, event.text = kind, number, who, text
        self._events.append(event)
        self._events_topic.publish(event)
        self.get_logger().info('%s %d %s: %s' % (kind, number, who or '-', text))

    def _entries(self) -> list[Entry]:
        """Return the holder and the queue."""
        return [e for e in (self.rules.holder, *self.rules.queue) if e is not None]

    def _publish_state(self) -> None:
        """Publish who has the robot and who waits."""
        rules, now = self.rules, self._now()
        message = ReservationState(
            stamp=self._stamp(now),
            status=getattr(ReservationState, rules.status),
            session_open=rules.session_open,
            recording=self._recorder.recording,
            above=sorted(rules.above),
        )
        if rules.holder is not None:
            message.holder = self._message(rules.holder, rules.holder.start)
        message.queue = [self._message(e, rules.expected_start(now, e)) for e in rules.queue]
        self._state_topic.publish(message)

    def _message(self, entry: Entry, start: float) -> Reservation:
        """Return a reservation as a message."""
        declared = time_message(entry.declared)
        return Reservation(
            id=entry.number,
            who=entry.who,
            purpose=entry.purpose,
            moves=entry.moves,
            declared=Duration(sec=declared.sec, nanosec=declared.nanosec),
            requested=self._stamp(entry.requested),
            start=self._stamp(start),
            end=self._stamp(entry.end),
        )

    def _save(self) -> None:
        """Keep the reservations for a restart."""
        if self._file is None:
            return
        try:
            saved = {**self.rules.saved(self._now()), 'recording': self._recorder.in_course}
            save(self._file, {**saved, 'date': time.time()})
        except OSError as error:
            self.get_logger().error('reservations not saved: %s' % error)

    def _restore(self) -> None:
        """Go on from the file of the last run, if there is one."""
        if self._file is None:
            return
        try:
            saved = load(self._file)
            if saved is None:
                return
            # a clock that went back tells nothing: no time has passed
            passed = max(0.0, time.time() - float(saved['date']))
            self.rules.restore(saved, passed)
            self._recorder.go_on(str(saved.get('recording', '')))
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.get_logger().error('reservations of before not read: %s' % error)


def main(arguments: list[str] | None = None) -> None:
    """Run the node until it is asked to end."""
    rclpy.init(args=arguments)
    node = ReservationNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
