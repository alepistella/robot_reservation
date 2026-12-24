# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Unit tests of the recorder machine, with a recorder made by the test. They need ROS 2."""

from typing import Any

import pytest

pytest.importorskip('rosbag2_interfaces')

from robot_reservation import states  # noqa: E402
from robot_reservation.recorder import Recorder  # noqa: E402


class Call:
    """A call with its answer, or with none."""

    def __init__(self, answer: Any) -> None:
        """Make the call."""
        self.answer = answer

    def done(self) -> bool:
        """Return whether the answer has come."""
        return self.answer is not None

    def result(self) -> Any:
        """Return the answer."""
        return self.answer


class Client:
    """A client of a service of the recorder of the test."""

    def __init__(self, bag: 'Bag', kind: Any, name: str) -> None:
        """Make the client."""
        self.bag, self.srv_type, self.name = bag, kind, name.rpartition('/')[2]

    def service_is_ready(self) -> bool:
        """Return whether the recorder is there."""
        return self.bag.there

    def remove_pending_request(self, call: Call) -> None:
        """Write that the call was given up."""
        self.bag.asked.append('forgotten')

    def call_async(self, request: Any) -> Call:
        """Answer as the test wants."""
        self.bag.asked.append(self.name)
        if self.bag.silent:
            return Call(None)
        answer = self.srv_type.Response()
        if self.name == 'is_paused':
            answer.paused = self.bag.paused
        if self.name == 'record':
            answer.return_code = self.bag.code
        return Call(answer)


class Bag:
    """The recorder of the test, and the node that makes its clients."""

    def __init__(self) -> None:
        """Make the bag."""
        self.there = True
        self.silent = self.paused = False
        self.code = 0
        self.asked: list[str] = []

    def create_client(self, kind: Any, name: str, callback_group: Any) -> Client:
        """Return a client of this recorder."""
        return Client(self, kind, name)


class Desk:
    """The machine with a clock."""

    def __init__(self, name: str = 'recorder') -> None:
        """Make the desk."""
        self.bag = Bag()
        self.now = 0.0
        self.news: list[str] = []
        self.machine = Recorder(self.bag, name, '/bags/', None, lambda text, error: None)
        self.machine.label = 'a'

    def go(self, seconds: float) -> list[str]:
        """Let the time pass; return the news."""
        for _ in range(round(seconds * 10)):
            self.now += 0.1
            self.machine.loop_manager(self.now)
        return self.machine.take_news()


@pytest.fixture
def desk() -> Desk:
    """Return a recorder ready, with nothing to record."""
    made = Desk()
    assert made.go(1.0) == []
    made.bag.asked.clear()
    return made


@pytest.mark.req('RES-052')
def test_a_file_from_start_to_end(desk: Desk) -> None:
    """Stop, resume and record at the start, a look now and then, stop at the end."""
    desk.machine.wanted = True
    assert desk.go(1.0) == ['recording /bags/a']
    assert desk.bag.asked == ['stop', 'resume', 'record']
    assert desk.machine.recording
    assert not desk.machine.settling
    assert desk.machine.in_course == '/bags/a'
    assert desk.go(6.0) == []
    assert desk.bag.asked[3:] == ['is_paused']
    desk.machine.wanted = False
    assert desk.go(1.0) == ['closed /bags/a']
    assert desk.machine.in_course == ''
    assert desk.machine.state == states.IDLE


@pytest.mark.req('RES-094')
def test_no_recorder_at_all() -> None:
    """A robot without a recorder holds nobody."""
    desk = Desk('')
    desk.machine.wanted = True
    assert desk.go(5.0) == []
    assert not desk.machine.settling
    assert not desk.machine.recording


@pytest.mark.req('RES-053', 'RES-093', 'RES-094')
def test_recorder_not_there_is_told_once_and_looked_for(desk: Desk) -> None:
    """The offers do not wait for ever; the file starts when the recorder comes."""
    desk.bag.there = False
    desk.machine.wanted = True
    assert desk.go(2.0) == []
    assert desk.machine.settling
    assert desk.go(2.0) == ['NOT RECORDING: it is not there']
    assert not desk.machine.settling
    assert desk.go(20.0) == []
    desk.bag.there = True
    assert desk.go(8.0) == ['recording /bags/a']


@pytest.mark.req('RES-053')
def test_refused_and_silent(desk: Desk) -> None:
    """A refusal and a silence are failures."""
    desk.bag.code = 1
    desk.machine.wanted = True
    assert desk.go(1.0) == ['NOT RECORDING: refused']
    assert desk.machine.in_course == ''
    desk.bag.code = 0
    assert desk.go(7.0) == ['recording /bags/a']
    desk.bag.silent = True
    desk.machine.wanted = False
    assert desk.go(7.0) == ['NOT CLOSED: no answer']
    assert desk.machine.in_course == '/bags/a'
    assert 'forgotten' in desk.bag.asked
    desk.bag.silent = False
    assert desk.go(8.0) == ['still recording /bags/a', 'closed /bags/a']


@pytest.mark.req('RES-053', 'RES-093')
def test_recorder_started_again_gets_a_new_file(desk: Desk) -> None:
    """One found in pause while it should write is told, and asked again."""
    desk.machine.wanted = True
    desk.go(1.0)
    desk.bag.paused = True
    desk.machine.label = 'b'
    assert desk.go(7.0) == ['INTERRUPTED /bags/a', 'recording /bags/b']


@pytest.mark.parametrize(('paused', 'news'), [(False, 'still recording'), (True, 'INTERRUPTED')])
@pytest.mark.req('RES-060')
def test_after_a_restart_of_the_node(paused: bool, news: str) -> None:
    """The file of before goes on if the recorder still writes it."""
    desk = Desk()
    desk.bag.paused = paused
    desk.machine.go_on('/bags/old')
    desk.machine.wanted = not paused
    assert desk.go(1.0) == [news + ' /bags/old']
    assert desk.machine.in_course == ('' if paused else '/bags/old')
    assert desk.bag.asked == (['is_paused', 'stop'] if paused else ['is_paused'])


@pytest.mark.req('RES-103')
def test_a_recorder_in_pause_is_stopped() -> None:
    """In pause it receives every topic and throws it away; after a stop it receives none."""
    desk = Desk()
    desk.bag.paused = True
    assert desk.go(10.0) == []
    assert desk.bag.asked == ['is_paused', 'stop']
    # Started again: it listens again.
    desk.bag.there = False
    assert desk.go(20.0) == []
    desk.bag.there = True
    assert desk.go(10.0) == []
    assert desk.bag.asked == ['is_paused', 'stop'] * 2
    desk.machine.wanted = True
    assert desk.go(1.0) == ['recording /bags/a']


@pytest.mark.req('RES-103')
def test_the_recording_of_others_goes_on() -> None:
    """A recorder that writes a file that the node did not ask is left alone."""
    desk = Desk()
    assert desk.go(20.0) == []
    assert desk.bag.asked == ['is_paused']
    assert not desk.machine.recording


@pytest.mark.req('RES-103')
def test_a_recorder_that_does_not_answer_is_no_news() -> None:
    """Nobody asked a recording: nothing is told, and the next one has its own news."""
    desk = Desk()
    desk.bag.silent = True
    assert desk.go(30.0) == []
    desk.machine.wanted = True
    assert desk.go(12.0) == ['NOT RECORDING: no answer']


@pytest.mark.req('RES-052', 'RES-103')
def test_a_recording_asked_while_the_recorder_is_looked_at() -> None:
    """The file has the name of the request."""
    desk = Desk()
    desk.bag.paused = True
    desk.go(0.2)
    desk.machine.label = 'b'
    desk.machine.wanted = True
    assert desk.go(2.0) == ['recording /bags/b']


@pytest.mark.req('RES-053')
def test_a_new_session_has_its_own_failure(desk: Desk) -> None:
    """One missing again is told again, and the offers wait for one that is back."""
    desk.bag.there = False
    desk.machine.wanted = True
    assert desk.go(4.0) == ['NOT RECORDING: it is not there']
    desk.machine.wanted = False
    desk.go(7.0)
    desk.machine.wanted = True
    assert desk.machine.settling
    assert desk.go(4.0) == ['NOT RECORDING: it is not there']
    desk.machine.wanted = False
    desk.go(7.0)
    desk.bag.there = True
    desk.machine.wanted = True
    assert desk.machine.settling
    assert desk.go(1.0) == ['recording /bags/a']


@pytest.mark.parametrize('pause', [0.0, 0.5, 2.0, 8.0])
@pytest.mark.req('RES-053', 'RES-099')
def test_a_recording_asked_again_at_once_has_its_own_failure(desk: Desk, pause: float) -> None:
    """Who asks again before the machine is back in IDLE is told too."""
    desk.bag.there = False
    desk.machine.wanted = True
    assert desk.go(4.0) == ['NOT RECORDING: it is not there']
    desk.machine.wanted = False
    desk.go(pause)
    desk.machine.wanted = True
    assert desk.go(10.0) == ['NOT RECORDING: it is not there']
