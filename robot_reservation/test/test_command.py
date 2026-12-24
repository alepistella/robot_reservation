# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Unit tests of the command of the agents, with a gateway made by the test."""

import argparse
import queue
import sys
from types import SimpleNamespace
from typing import Any

import pytest

from robot_reservation import command

ZERO = {'sec': 0, 'nanosec': 0}


def entry(number: int, who: str, end: int = 0) -> dict[str, Any]:
    """Return a reservation as the gateway gives it."""
    return {
        'id': number, 'who': who, 'purpose': 'test', 'moves': False, 'start': {**ZERO, 'sec': 5},
        'end': {**ZERO, 'sec': end},
    }  # fmt: skip


def state(status: int, holder: Any = None, waiting: Any = ()) -> dict[str, Any]:
    """Return a state as the gateway gives it."""
    return {
        'status': status, 'session_open': False, 'recording': True, 'above': ['gamepad'],
        'holder': holder or entry(0, ''), 'queue': list(waiting),
    }  # fmt: skip


def event(when: int, kind: str, number: int, who: str, text: str = 'x') -> dict[str, Any]:
    """Return an event as the gateway gives it."""
    return {
        'sequence': when, 'stamp': {**ZERO, 'sec': when}, 'kind': kind, 'id': number, 'who': who,
        'text': text,
    }  # fmt: skip


class Fake:
    """A gateway that gives what the test put in it and keeps what was asked."""

    def __init__(self, **topics: Any) -> None:
        """Make the fake."""
        self.topics = topics
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.answers: dict[str, dict[str, Any]] = {}
        self.closed = False

    def __call__(self, host: str, port: int, namespace: str) -> 'Fake':
        """Take the place of the class of the gateway."""
        return self

    def listen(self, name: str, kind: str) -> Any:
        """Return the messages of a topic."""
        arrived: Any = queue.Queue()
        for message in self.topics.get(name, []):
            arrived.put(message)
        return arrived

    def call(self, name: str, kind: str, /, **fields: Any) -> dict[str, Any]:
        """Keep a call and answer."""
        if name == 'get_events':
            events = self.topics.get('events', [])
            return {'events': [e for e in events if e['sequence'] > fields['after']]}
        self.asked.append((name, fields))
        return self.answers.get(name, {'success': True, 'message': name + ' done'})

    def close(self) -> None:
        """Keep that it was closed."""
        self.closed = True


def run(fake: Fake, *words: str) -> int:
    """Run the command on a fake gateway."""
    result = command.main(list(words), connect=fake)
    assert fake.closed
    return result


@pytest.mark.parametrize(
    ('text', 'value'), [('90', 90), ('90s', 90), ('10m', 600), ('1.5h', 5400)]
)
@pytest.mark.req('RES-081')
def test_durations(text: str, value: int) -> None:
    """Seconds, minutes and hours."""
    assert command.seconds(text) == value


@pytest.mark.parametrize('text', ['', 'ten', '10d', '-5m'])
@pytest.mark.req('RES-081')
def test_wrong_durations(text: str) -> None:
    """Anything else is refused."""
    with pytest.raises(argparse.ArgumentTypeError):
        command.seconds(text)


@pytest.mark.req('RES-082')
def test_reserve_waits_then_takes(capsys: pytest.CaptureFixture[str]) -> None:
    """The command ends when the robot is taken."""
    fake = Fake(
        state=[
            state(command.FREE),
            state(command.ACTIVE, entry(6, 'beta', 9), [entry(7, 'alfa')]),
            state(command.OFFERED, entry(7, 'alfa')),
        ]
    )
    fake.answers['request'] = {
        'success': True, 'message': 'number 1 in the queue', 'id': 7, 'position': 1,
        'expected_start': ZERO,
    }  # fmt: skip
    words = ('reserve', '--as', 'alfa', '--for', '2m', '--why', 'still', '--moves')
    assert run(fake, *words) == command.DONE
    assert fake.asked[0][1] == {'who': 'alfa', 'purpose': 'still', 'duration': 120, 'moves': True}
    assert fake.asked[1] == ('take', {'id': 7, 'text': ''})
    assert 'reservation 7' in capsys.readouterr().out


@pytest.mark.req('RES-082')
def test_reserve_refused_and_lost() -> None:
    """A refusal, and a reservation ended by the owner while it waits."""
    words = ('reserve', '--as', 'alfa', '--for', '2m', '--why', 'still')
    fake = Fake()
    fake.answers['request'] = {'success': False, 'message': 'no'}
    assert run(fake, *words) == command.REFUSED
    fake = Fake(
        state=[state(command.ACTIVE, entry(6, 'b'), [entry(7, 'alfa')]), state(command.FREE)]
    )
    fake.answers['request'] = {'success': True, 'message': '', 'id': 7, 'position': 0}
    assert run(fake, *words) == command.REFUSED


@pytest.mark.req('RES-082')
def test_reserve_interrupted_leaves_the_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    """Who stops waiting does not stay in the queue."""
    fake = Fake()
    fake.answers['request'] = {'success': True, 'message': '', 'id': 7, 'position': 0}

    class Interrupted:
        """A topic whose wait is interrupted."""

        def get(self, timeout: float) -> Any:
            """Be interrupted while waiting."""
            raise KeyboardInterrupt

    monkeypatch.setattr(fake, 'listen', lambda name, kind: Interrupted())
    words = ('reserve', '--as', 'alfa', '--for', '2m', '--why', 'still')
    assert run(fake, *words) == command.REFUSED
    assert fake.asked[-1][0] == 'release'


@pytest.mark.req('RES-082')
def test_watch_ends_at_the_news_for_me(capsys: pytest.CaptureFixture[str]) -> None:
    """News of others, old news and news that ask nothing do not wake."""
    fake = Fake(
        state=[state(command.ACTIVE, entry(7, 'alfa', 99))],
        events=[
            event(1, 'WARNED', 3, 'alfa'), event(2, 'WARNED', 7, 'alfa'),
            event(3, 'STEP', 7, 'alfa'), event(4, 'WARNED', 8, 'beta'),
            event(5, 'RELEASE_ASKED', 7, 'alfa'),
        ],
    )  # fmt: skip
    assert run(fake, 'watch', '--as', 'alfa', '--after', '2') == command.DONE
    told = capsys.readouterr().out
    assert 'RELEASE_ASKED' in told
    assert '--after 5' in told
    assert 'WARNED' not in told


@pytest.mark.req('RES-082')
def test_watch_of_who_waits_ends_at_the_answer(capsys: pytest.CaptureFixture[str]) -> None:
    """Who asked the release is told the answer, and not that of another."""
    fake = Fake(
        state=[state(command.ACTIVE, entry(6, 'beta', 9), [entry(7, 'alfa')])],
        events=[event(1, 'ANSWERED', 6, 'beta', 'to gamma: no')],
    )
    fake.topics['events'].append(event(2, 'ANSWERED', 6, 'beta', 'to gamma, alfa: soon'))
    assert run(fake, 'watch', '--as', 'alfa') == command.DONE
    told = capsys.readouterr().out
    assert 'soon' in told
    assert ': no' not in told


@pytest.mark.req('RES-082')
def test_watch_ends_when_the_robot_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    """A short silence is waited for, a long one is the end."""
    fake = Fake(state=[state(command.ACTIVE, entry(7, 'alfa', 99))])
    asked = []

    def gone(name: str, kind: str, /, **fields: Any) -> Any:
        """Note the call and tell that the robot is not there."""
        asked.append(name)
        raise command.NotThereError('no answer')

    monkeypatch.setattr(fake, 'call', gone)
    monkeypatch.setattr(command, 'LOST_S', 0.5)
    monkeypatch.setattr(command, 'STATE_S', 0.01)
    assert run(fake, 'watch', '--as', 'alfa') == command.NOT_THERE
    assert len(asked) == 2


@pytest.mark.req('RES-098')
def test_failure_of_the_command_is_not_a_refusal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """What is broken here has a status of its own."""
    fake = Fake()
    monkeypatch.setattr(fake, 'call', lambda *a, **k: {})
    assert run(fake, 'session', 'open', 'go') == command.BROKEN


@pytest.mark.parametrize(
    ('words', 'service', 'fields'),
    [
        (('release', '--as', 'alfa', 'good'), 'release', {'text': 'good'}),
        (('ask-release', '--as', 'alfa', 'please'), 'ask_release', {'text': 'please'}),
        (('answer', '--as', 'alfa', 'soon'), 'answer', {'text': 'soon'}),
        (('resume', '--as', 'alfa'), 'resume', {'text': ''}),
        (('end', '--as', 'alfa', 'I need it'), 'end', {'text': 'I need it'}),
        (('allow-stop-release', '--as', 'alfa', 'yes'), 'allow_stop_release', {'text': 'yes'}),
        (('extend', '--as', 'alfa', '--for', '5m'), 'extend', {'duration': 300}),
        (('note', '--as', 'alfa', 'STEP', 'run 1'), 'note', {'kind': 'STEP', 'text': 'run 1'}),
    ],
)
@pytest.mark.req('RES-081')
def test_acts_find_the_number_by_the_name(
    words: tuple[str, ...], service: str, fields: dict[str, Any]
) -> None:
    """The agent gives its name; the number is read from the state."""
    fake = Fake(state=[state(command.ACTIVE, entry(6, 'beta', 9), [entry(7, 'alfa')])])
    assert run(fake, *words) == command.DONE
    assert fake.asked == [(service, {'id': 7, **fields})]


@pytest.mark.req('RES-081', 'RES-098')
def test_act_without_a_reservation(capsys: pytest.CaptureFixture[str]) -> None:
    """There is nothing to act on."""
    assert run(Fake(state=[state(command.FREE)]), 'resume', '--as', 'alfa') == command.REFUSED


@pytest.mark.req('RES-081')
def test_session() -> None:
    """The words of the owner go with the opening."""
    fake = Fake()
    assert run(fake, 'session', 'open', 'go') == command.DONE
    assert fake.asked == [('session', {'open': True, 'text': 'go'})]


@pytest.mark.req('RES-081')
def test_status_and_timeline(capsys: pytest.CaptureFixture[str]) -> None:
    """The holder, the queue and the last lines of the timeline."""
    fake = Fake(
        state=[state(command.ACTIVE, entry(6, 'beta', 9), [entry(7, 'alfa')])],
        events=[event(1, 'ASKED', 6, 'beta'), event(2, 'TAKEN', 6, 'beta')],
    )
    assert run(fake, 'status', '--events', '1') == command.DONE
    told = capsys.readouterr().out
    for words in ('robot active', 'above: gamepad', 'holder  6 beta', 'queue 1 7 alfa', 'TAKEN'):
        assert words in told
    assert 'ASKED' not in told


@pytest.mark.req('RES-081')
def test_status_of_a_free_robot(capsys: pytest.CaptureFixture[str]) -> None:
    """Who waits for the session is in the queue even with the robot free."""
    assert run(Fake(state=[state(command.FREE, waiting=[entry(7, 'a')])]), 'status') == 0
    assert 'queue 1 7 a' in capsys.readouterr().out


@pytest.mark.req('RES-081', 'RES-098')
def test_robot_not_there(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """It says so, with a status of its own."""
    monkeypatch.setattr(command, 'STATE_S', 0.01)
    assert run(Fake(), 'status') == command.NOT_THERE

    def nobody(host: str, port: int, namespace: str) -> Any:
        """Tell that there is no gateway."""
        raise command.NotThereError('no gateway')

    assert command.main(['status'], connect=nobody) == command.NOT_THERE
    assert 'off or not reachable' in capsys.readouterr().err


@pytest.mark.req('RES-098')
def test_a_robot_that_is_off_is_told_in_five_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    """The connection has a shorter wait than an answer of a robot that is there."""
    waited: list[float] = []

    class Ros:
        """A robot that is off."""

        def __init__(self, host: str, port: int) -> None:
            """Make it."""

        def run(self, timeout: float) -> None:
            """Keep the wait and give up."""
            waited.append(timeout)
            raise TimeoutError

    monkeypatch.setitem(sys.modules, 'roslibpy', SimpleNamespace(Ros=Ros))
    with pytest.raises(command.NotThereError):
        command.Gateway('robot', 9091, '')
    assert waited == [5.0]


@pytest.mark.req('RES-081', 'RES-098')
def test_interrupted_anywhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """The end asked by the system closes the connection."""
    fake = Fake()
    monkeypatch.setattr(fake, 'call', lambda *a, **k: command.interrupt(15, None))
    assert run(fake, 'session', 'open', 'go') == command.REFUSED


@pytest.mark.req('RES-070', 'RES-081')
@pytest.mark.parametrize('before', [True, False])
def test_which_robot(before: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """The robot is told before the order or after it, or in the environment."""
    seen = []

    def nobody(host: str, port: int, namespace: str) -> Any:
        """Note where the gateway was looked for and tell that there is none."""
        seen.append((host, port, namespace))
        raise command.NotThereError('no gateway')

    monkeypatch.setenv('RESERVATION_HOST', 'bench')
    where = ['--robot', 'rover1', '--port', '9']
    command.main([*where, 'status'] if before else ['status', *where], connect=nobody)
    command.main(['status'], connect=nobody)
    assert seen == [('bench', 9, 'rover1'), ('bench', 9091, '')]


@pytest.mark.req('RES-082')
def test_watch_ends_when_the_reservation_is_gone(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """After an error of the node there is no event with the name: the watch ends all the same."""
    monkeypatch.setattr(command, 'STATE_S', 0.01)
    fake = Fake(
        state=[state(command.ACTIVE, entry(7, 'alfa', 9)), state(command.FREE)],
        events=[event(1, 'RESTARTED', 0, '')],
    )
    assert run(fake, 'watch', '--as', 'alfa') == command.DONE
    assert 'over' in capsys.readouterr().out


@pytest.mark.req('RES-082')
def test_watch_with_nothing_to_wait_for() -> None:
    """Without a reservation no news would come."""
    fake = Fake(state=[state(command.FREE)])
    assert run(fake, 'watch', '--as', 'alfa') == command.REFUSED
