# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Start and stop of the ROS 2 recorder (rosbag2) through its own services.

The recorder is a node of rosbag2 that runs beside the robot. A recording is
asked as stop, resume, record, a state for each call: one that records already
refuses a new file, after a stop the recorder stays in pause, and one in pause at
the record loses the latched topics, which are sent only once. No call waits.

In pause the recorder receives every topic and throws it away; after a stop it receives
none. One found in pause while nothing is to be recorded, as after its start, is stopped.
"""

from typing import Any

from rclpy.node import Node

from robot_reservation import states
from robot_reservation.machine import ErrorPolicy
from robot_reservation.machine import Say
from robot_reservation.machine import StateMachine

ANSWER_S = 5.0  # an answer that takes longer is taken as lost
RETRY_S = 5.0
CHECK_S = 5.0  # between two questions to a recorder that records
FINDING_S = 3.0  # a node just started needs a while to find the services of the others


class Recorder(StateMachine):
    """The recorder seen from the reservation."""

    NAMES = states.RECORDER_NAMES
    TRANSITIONS = states.RECORDER_TRANSITIONS

    def __init__(self, node: Node, name: str, directory: str, group: Any, say: Say) -> None:
        # no retry in ERROR: a recorder that is not there is looked for every RETRY_S
        """Make the recorder."""
        super().__init__('recorder', ErrorPolicy(0, 0.0, RETRY_S), say)
        self.recorder = name  # empty: there is no recorder
        self._wanted = False
        self.label = ''  # input: name of the next file
        self.uri = ''  # file in course, or the last one
        self.failure_told = False  # the failure of now is already in the news
        self.looking = False  # the file of before a restart may still be written: not known yet
        self._may_be_open = False  # the recorder was asked to write `uri` and not to close it
        self._at_rest = False  # stopped by the node, or writing for others: nothing to do
        self._node = node
        self._directory = directory.rstrip('/')
        self._group = group
        self._services: dict[int, Any] = {}  # client of the call that each state makes
        self._future: Any = None
        self._news: list[str] = []
        self.handlers.update(
            {
                states.WAIT_FOR_RECORDER: self._state_wait_for_recorder,
                states.STOP_BEFORE: self._state_stop_before,
                states.RESUME: self._state_resume,
                states.RECORD: self._state_record,
                states.RECORDING: self._state_recording,
                states.CHECK: self._state_check,
                states.CLOSE: self._state_close,
            }
        )

    def go_on(self, uri: str) -> None:
        """After a restart of the node, keep the file in course if there is still one."""
        self.uri = uri
        self._may_be_open = self.looking = bool(uri)

    @property
    def wanted(self) -> bool:
        """Return whether something is to be recorded: an input."""
        return self._wanted

    @wanted.setter
    def wanted(self, wanted: bool) -> None:
        """Take the input; what is asked anew has its own news, in whatever state."""
        if wanted and not self._wanted:
            self.failure_told = False
        self._wanted = wanted

    @property
    def recording(self) -> bool:
        """Return whether a file is being written."""
        return self.state in (states.RECORDING, states.CHECK, states.CLOSE)

    @property
    def settling(self) -> bool:
        """Return whether a start is still to come: not recording and not failed."""
        there = self.state in (states.RECORDING, states.CHECK)
        return bool(self.recorder) and not there and not self.failure_told

    @property
    def in_course(self) -> str:
        """Return the file that is, or may still be, open."""
        return self.uri if self._may_be_open else ''

    def take_news(self) -> list[str]:
        """Return what happened since the last call."""
        news, self._news = self._news, []
        return news

    # ---- states --------------------------------------------------------------------
    def on_enter_state(self, state: int) -> None:
        """Forget the call of the state before."""
        self._future = None

    def state_setup(self, now: float) -> None:
        """Make the clients; ask for a file that may still be open."""
        if self.recorder and not self._services:
            # Only here: a robot without a recorder does not need its interfaces.
            from rosbag2_interfaces.srv import IsPaused
            from rosbag2_interfaces.srv import Record
            from rosbag2_interfaces.srv import Resume
            from rosbag2_interfaces.srv import Stop

            def client(kind: Any, name: str) -> Any:
                """Make the client of one service of the recorder."""
                return self._node.create_client(
                    kind, self.recorder + '/' + name, callback_group=self._group
                )

            stop, paused = client(Stop, 'stop'), client(IsPaused, 'is_paused')
            self._services = {
                states.STOP_BEFORE: stop,
                states.RESUME: client(Resume, 'resume'),
                states.RECORD: client(Record, 'record'),
                states.CLOSE: stop,
                states.CHECK: paused,
                states.WAIT_FOR_RECORDER: paused,
            }
        maybe = bool(self.recorder) and self._may_be_open
        self.change_machine_state(states.WAIT_FOR_RECORDER if maybe else states.IDLE)

    def _state_wait_for_recorder(self, now: float) -> None:
        """Ask a recorder found at a start, of the node or its own, what it does."""
        self._look(now, 'still recording ' + self.uri)

    def state_idle(self, now: float) -> None:
        """Wait until something is to be recorded."""
        if not self.wanted:
            self.failure_told = False  # the next recording has its own news
        if not self.recorder:
            return
        there = self._services[states.WAIT_FOR_RECORDER].service_is_ready()
        self._at_rest = self._at_rest and there
        if self.wanted:
            self.change_machine_state(states.STOP_BEFORE)
        elif there and not self._at_rest:
            self.change_machine_state(states.WAIT_FOR_RECORDER)

    def _state_stop_before(self, now: float) -> None:
        """Close what the recorder may be writing for others, or end its pause."""
        if self._ask(now) is None:
            return
        self._at_rest = True
        if self.wanted:
            self.uri = (self._directory + '/' if self._directory else '') + self.label
            self.change_machine_state(states.RESUME)
        else:
            self.change_machine_state(states.IDLE)

    def _state_resume(self, now: float) -> None:
        """Take the recorder out of its pause."""
        if self._ask(now) is not None:
            self.change_machine_state(states.RECORD)

    def _state_record(self, now: float) -> None:
        """Ask the new file."""
        self._may_be_open = True
        result = self._ask(now, uri=self.uri)
        if result is None:
            return
        if getattr(result, 'return_code', 0) != 0:
            self._may_be_open = False
            self.fail(result.error_string or 'refused')
            return
        self._done('recording ' + self.uri)
        self.change_machine_state(states.RECORDING)

    def _state_recording(self, now: float) -> None:
        """Close when nothing is to be recorded; else look at the recorder now and then."""
        if not self.wanted:
            self.change_machine_state(states.CLOSE)
        elif self.in_state_for(now) > CHECK_S:
            self.change_machine_state(states.CHECK)

    def _state_check(self, now: float) -> None:
        """Ask the recorder if it writes: one started again, or stopped, is in pause."""
        self._look(now, '')

    def _state_close(self, now: float) -> None:
        """Close the file."""
        if self._ask(now) is not None:
            self._may_be_open = False
            self._done('closed ' + self.uri)
            self.change_machine_state(states.IDLE)

    def fail(self, reason: str) -> None:
        """Tell the failure once, until something works again; only of what was asked."""
        if not self.failure_told and (self.wanted or self._may_be_open):
            what = 'NOT CLOSED' if self.state == states.CLOSE else 'NOT RECORDING'
            self._news.append('%s: %s' % (what, reason))
        self.failure_told = True
        super().fail(reason)

    # ---- inside --------------------------------------------------------------------
    def _look(self, now: float, words: str) -> None:
        """Ask whether the recorder writes, and go where the answer says."""
        result = self._ask(now)
        if result is None:
            return
        self.looking = False
        ours = self._may_be_open
        self._may_be_open = ours and not result.paused
        if result.paused:
            self._done('INTERRUPTED ' + self.uri if ours else '')
            self.change_machine_state(states.STOP_BEFORE)
        elif ours:
            self._done(words)
            self.change_machine_state(states.RECORDING)
        else:
            self._done('')
            self._at_rest = True  # what others record is left alone
            self.change_machine_state(states.IDLE)

    def _done(self, words: str) -> None:
        """Tell what was done; a failure after this one is a new one."""
        self.failure_told = False
        self.operational()
        if words:
            self._news.append(words)

    def _ask(self, now: float, **fields: Any) -> Any:
        """Make the call of the state once; return its answer when it has come."""
        client = self._services[self.state]
        if self._future is None:
            if client.service_is_ready():
                self._future = client.call_async(client.srv_type.Request(**fields))
            elif self.in_state_for(now) > FINDING_S:
                self.fail('it is not there')
        elif self._future.done():
            return self._future.result()
        elif self.in_state_for(now) > ANSWER_S:
            client.remove_pending_request(self._future)
            self.fail('no answer')
        return None
