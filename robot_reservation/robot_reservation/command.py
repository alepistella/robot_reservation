# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Command `reservation`: the reservation from a computer without ROS 2, through the gateway.

    reservation reserve --as alfa --for 10m --why "straight, 0.2 m/s, carpet" --moves
    reservation note --as alfa STEP "run 2 of 5"
    reservation watch --as alfa
    reservation release --as alfa "5 runs, all good"
    reservation run --as alfa --for 10m --why "straight, 0.2 m/s" --moves -- ./trial.sh

`reserve` and `watch` end when there is something to do: left in the
background, their end wakes who started them. Exit status: 0 done, 1 refused,
2 wrong words, 3 the robot is not there, 4 this command does not work. `run` has
the one of its program, and 124 when the reservation ended before it.
"""

import argparse
from collections.abc import Callable
import contextlib
import datetime
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from typing import Any

DONE = 0
REFUSED = 1
WRONG = 2
NOT_THERE = 3
BROKEN = 4
OVER = 124  # as the command timeout
OVER_BEFORE = 'the reservation is over'
FREE, OFFERED, ACTIVE, SUSPENDED = range(4)
STATUS = ('free', 'offered', 'active', 'suspended')
PACKAGE = 'robot_reservation_interfaces'
WAKING = ('RELEASE_ASKED', 'WARNED', 'SUSPENDED', 'CLEARED', 'EXPIRED', 'ENDED', 'NOT_TAKEN')
ENDS = ('RELEASED', 'EXPIRED', 'ENDED', 'CANCELLED', 'NOT_TAKEN')
CONNECT_S = 5.0
ANSWER_S = 10.0
STATE_S = 5.0
BELL_S = 0.2
TERM_S = 10.0
LOST_S = 30.0  # without an answer: a gateway that starts again takes less
INSTALL = (
    'pip install "robot_reservation[command] @ '
    'git+https://github.com/alepistella/robot_reservation#subdirectory=robot_reservation"'
)
UNITS = {'s': 1.0, 'm': 60.0, 'h': 3600.0}


class NotThereError(Exception):
    """The robot, its gateway or the reservation does not answer."""


class NoLibraryError(Exception):
    """The library that speaks to the gateway is not installed."""


class Gateway:
    """The reservation seen through rosbridge; one connection for each run."""

    def __init__(self, host: str, port: int, namespace: str) -> None:
        """Make the gateway."""
        try:
            import roslibpy  # here, so that the rest is tested without it
        except ModuleNotFoundError as error:
            raise NoLibraryError(str(error)) from error

        self._library = roslibpy
        self._root = ('/' + namespace.strip('/')).rstrip('/') + '/reservation/'
        self._ros = roslibpy.Ros(host, port)
        try:
            self._ros.run(CONNECT_S)
        except Exception as error:
            raise NotThereError('no gateway at %s:%d' % (host, port)) from error

    def call(self, name: str, kind: str, /, **fields: Any) -> dict[str, Any]:
        """Call a service of the reservation."""
        service = self._library.Service(self._ros, self._root + name, PACKAGE + '/srv/' + kind)
        try:
            return dict(service.call(self._library.ServiceRequest(fields), timeout=ANSWER_S))
        except Exception as error:
            raise NotThereError('no answer from the reservation: %s' % error) from error

    def listen(self, name: str, kind: str) -> 'queue.Queue[dict[str, Any]]':
        """Return the queue where the messages of a topic arrive."""
        arrived: queue.Queue[dict[str, Any]] = queue.Queue()
        topic = self._library.Topic(self._ros, self._root + name, PACKAGE + '/msg/' + kind)
        topic.subscribe(arrived.put)
        return arrived

    def close(self) -> None:
        """End the connection."""
        self._ros.terminate()


def seconds(text: str) -> float:
    """Read a duration such as 90, 90s, 10m or 1.5h."""
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([smh]?)', text.strip())
    if match is None:
        raise argparse.ArgumentTypeError('%r is not a duration: 90s, 10m, 1.5h' % text)
    return float(match[1]) * UNITS[match[2] or 's']


def stamp(message: dict[str, Any]) -> float:
    """Return a time of a message in seconds."""
    return float(message['sec']) + float(message['nanosec']) * 1.0e-9


def clock(value: float) -> str:
    """Return a time as the hour of this computer."""
    return datetime.datetime.fromtimestamp(value).strftime('%H:%M:%S') if value else 'not known'


def line(event: dict[str, Any]) -> str:
    """Return an event as a line of the timeline."""
    return '%s  %-14s %4d  %-10s %s' % (
        clock(stamp(event['stamp'])), event['kind'], event['id'], event['who'] or '-',
        event['text'],
    )  # fmt: skip


def first_state(states: 'queue.Queue[dict[str, Any]]') -> dict[str, Any]:
    """Return the state of the reservation."""
    try:
        return states.get(timeout=STATE_S)
    except queue.Empty:
        raise NotThereError('the reservation does not tell its state') from None


def entries(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the holder, when there is one, and the queue."""
    return ([state['holder']] if state['status'] != FREE else []) + state['queue']


class Timeline:
    """The events after one, asked to the service: a late reader of the topic misses some."""

    def __init__(self, gateway: Any, after: int = 0) -> None:
        """Make the timeline."""
        self.after = after
        self._gateway = gateway
        self._heard = time.monotonic()

    def news(self) -> list[dict[str, Any]]:
        """Return the new events; raise NotThereError after a long time with no answer."""
        try:
            events = self._gateway.call('get_events', 'GetEvents', after=self.after)['events']
        except NotThereError:
            if time.monotonic() - self._heard > LOST_S:
                raise
            time.sleep(1.0)
            return []
        self._heard = time.monotonic()
        if events:
            self.after = int(events[-1]['sequence'])
        return list(events)


def number_of(state: dict[str, Any], who: str) -> int | None:
    """Return the number of the open reservation of a name."""
    return next((int(entry['id']) for entry in entries(state) if entry['who'] == who), None)


def say(answer: dict[str, Any]) -> int:
    """Print an answer and return the exit status."""
    print(answer['message'], flush=True)
    return DONE if answer['success'] else REFUSED


def reserve(gateway: Any, words: argparse.Namespace) -> int:
    """Ask the robot, wait for the turn and take it."""
    return obtain(gateway, words)[0]


def obtain(gateway: Any, words: argparse.Namespace) -> tuple[int, int]:
    """Do it; return the exit status and the number of the reservation."""
    states = gateway.listen('state', 'ReservationState')
    answer = gateway.call(
        'request', 'RequestReservation',
        who=words.who, purpose=words.why, duration=words.duration, moves=words.moves,
    )  # fmt: skip
    if not answer['success']:
        return say(answer), 0
    number = int(answer['id'])
    print('reservation %d: %s' % (number, answer['message']), flush=True)
    if answer['position'] and stamp(answer['expected_start']):
        print('expected start %s' % clock(stamp(answer['expected_start'])), flush=True)
    seen = False
    timeline = Timeline(gateway)
    try:
        while True:
            try:
                state = states.get(timeout=STATE_S)
            except queue.Empty:
                timeline.news()  # only to know that the robot is still there
                continue
            found = number in [entry['id'] for entry in entries(state)]
            seen = seen or found
            if state['status'] == OFFERED and state['holder']['id'] == number:
                return say(gateway.call('take', 'ReservationCommand', id=number, text='')), number
            if seen and not found:
                print('the reservation %d is over: see the timeline' % number, flush=True)
                return REFUSED, number
    except KeyboardInterrupt:
        gateway.call('release', 'ReservationCommand', id=number, text='the wait was interrupted')
        print('left the queue', flush=True)
        return REFUSED, number


def concerns(event: dict[str, Any], who: str, number: int | None) -> bool:
    """Return whether an event must wake a name."""
    if event['kind'] == 'ANSWERED':
        askers = event['text'].partition(': ')[0].removeprefix('to ').split(', ')
        return event['who'] != who and who in askers
    mine = event['who'] == who and (number is None or event['id'] == number)
    return mine and event['kind'] in WAKING


def watch(gateway: Any, words: argparse.Namespace) -> int:
    """Wait for something that the name must know; print it and end."""
    bell = gateway.listen('events', 'ReservationEvent')  # it only tells when to ask
    states = gateway.listen('state', 'ReservationState')
    state = first_state(states)
    number = number_of(state, words.who)
    timeline = Timeline(gateway, words.after)
    while True:
        there = number in [entry['id'] for entry in entries(state)]
        news = [event for event in timeline.news() if concerns(event, words.who, number)]
        if news:
            print('\n'.join(line(event) for event in news))
            print(
                'to wait for the next: reservation watch --as %s --after %d'
                % (words.who, timeline.after),
                flush=True,
            )
            return DONE
        if not there:  # after an error of the node, for example
            if number is None:
                print('%s has no open reservation' % words.who, flush=True)
                return REFUSED
            print('the reservation %d is over: see the timeline' % number, flush=True)
            return DONE
        with contextlib.suppress(queue.Empty):
            bell.get(timeout=STATE_S)
        with contextlib.suppress(queue.Empty):
            while True:
                state = states.get_nowait()


def held(gateway: Any, number: int, stopped: threading.Event) -> str:
    """Return why the commands of the reservation just taken do not pass, empty when they do."""
    states = gateway.listen('state', 'ReservationState')
    while not stopped.is_set():
        state = first_state(states)
        if number not in [entry['id'] for entry in entries(state)]:
            return OVER_BEFORE
        if state['status'] in (ACTIVE, SUSPENDED):
            return '' if state['status'] == ACTIVE else 'the robot was given suspended'
    return 'stopped'


class Holding:
    """What happens to a reservation while a program uses the robot."""

    def __init__(self, gateway: Any, number: int) -> None:
        """Follow one reservation."""
        self.over = False
        self.by_session = False  # the program closed its session: it is left to its end
        self._number = number
        self._bell = gateway.listen('events', 'ReservationEvent')
        self._states = gateway.listen('state', 'ReservationState')
        self._timeline = Timeline(gateway)
        self._asked = 0.0
        self._last = ''

    def look(self) -> None:
        """Wait a moment, then read what is new."""
        rang = False
        with contextlib.suppress(queue.Empty):
            self._bell.get(timeout=BELL_S)
            rang = True
        if self.over or not (rang or time.monotonic() - self._asked >= STATE_S):
            return
        self._asked = time.monotonic()
        gone = False
        with contextlib.suppress(queue.Empty):
            while True:
                state = self._states.get_nowait()
                gone = self._number not in [entry['id'] for entry in entries(state)]
        self._read()  # after the state: the event that explains it is there
        if gone and not self.over:
            print('the reservation %d is over: see the timeline' % self._number, flush=True)
            self.over = True

    def _read(self) -> None:
        """Print the news of this reservation and note its end."""
        for event in self._timeline.news():
            if event['id'] == self._number and event['kind'] in WAKING:
                print(line(event), flush=True)
            if event['id'] == self._number and event['kind'] in ENDS:
                self.over = True
                self.by_session = self._last == 'SESSION_CLOSED'
            self._last = event['kind']


def end_program(process: 'subprocess.Popen[bytes]') -> None:
    """End a program and all that it started: asked first, then by force."""
    with contextlib.suppress(OSError):  # nothing of it is left
        os.killpg(process.pid, signal.SIGTERM)
        limit = time.monotonic() + TERM_S
        while time.monotonic() < limit:
            process.poll()
            os.killpg(process.pid, 0)
            time.sleep(0.05)
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def follow(holding: Holding, process: 'subprocess.Popen[bytes]', stopped: threading.Event) -> str:
    """Wait for the end of the program, or end it; return why it was ended."""
    try:
        while process.poll() is None:
            if stopped.is_set():
                return 'stopped, '
            if holding.over and not holding.by_session:
                return 'over'
            holding.look()
        return ''
    finally:
        end_program(process)  # also what it left in the background


def run_program(gateway: Any, words: argparse.Namespace) -> int:
    """Take the robot, run a program with it and give it back at the end of the program."""
    program = words.program[1:] if words.program[:1] == ['--'] else words.program
    name = os.path.basename(program[0]) if program else ''
    if not program or shutil.which(program[0]) is None:
        print('no program to run: %s' % ' '.join(program), file=sys.stderr)
        return WRONG
    result, number = obtain(gateway, words)
    if result != DONE:
        return result
    stopped = threading.Event()
    before = {
        which: signal.signal(which, lambda *_: stopped.set())
        for which in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    }
    result, outcome, why, holding = REFUSED, 'not started', '', None
    try:
        why = held(gateway, number, stopped)
        if why:
            outcome = 'not started: ' + why
            print('%s (reservation %d)' % (outcome, number), flush=True)
            return result
        holding = Holding(gateway, number)
        process = subprocess.Popen(  # noqa: S603
            program,
            start_new_session=True,  # so that all it starts is ended with it
            env={
                **os.environ, 'RESERVATION_AS': words.who, 'RESERVATION_HOST': words.host,
                'RESERVATION_PORT': str(words.port), 'RESERVATION_NAMESPACE': words.namespace,
            },
        )  # fmt: skip
        outcome = '%s: ended, no answer from the reservation' % name
        why = follow(holding, process, stopped)
        result = process.returncode if process.returncode >= 0 else 128 - process.returncode
        outcome = '%s: %sexit status %d' % (name, why, result)
        if why == 'over':
            result = OVER
    except OSError as error:
        outcome, result = 'not started: %s' % error, WRONG
        print(outcome, file=sys.stderr)
    finally:
        if why != OVER_BEFORE and (holding is None or not holding.over):
            try:
                say(gateway.call('release', 'ReservationCommand', id=number, text=outcome))
            except NotThereError as error:
                print('not released: %s' % error, file=sys.stderr)
        for which, handler in before.items():
            signal.signal(which, handler)
    return result


def report(gateway: Any, words: argparse.Namespace) -> int:
    """Print the use of the robot, from the events that the node keeps."""
    events = gateway.call('get_events', 'GetEvents', after=0)['events']
    if not events:
        print('no event since the start of the node')
        return DONE
    first, last = stamp(events[0]['stamp']), stamp(events[-1]['stamp'])
    asked: dict[int, float] = {}  # when each one that waits asked
    taken: dict[int, tuple[str, float]] = {}  # who has the robot, and since when
    rows: dict[str, list[float]] = {}  # times, then seconds asked, used and waited

    def add(who: str, *values: float) -> None:
        """Add to the row of a name."""
        rows[who] = [a + b for a, b in zip(rows.get(who, [0.0] * 4), values, strict=True)]

    for event in events:
        kind, number, who, now = event['kind'], event['id'], event['who'], stamp(event['stamp'])
        amount = float((re.findall(r'(\d+) s\b', event['text']) or ['0'])[-1])
        if kind == 'ASKED':
            asked[number] = now
        elif kind == 'TAKEN':
            taken[number] = who, now
            add(who, 1, amount, 0, now - asked.pop(number, now))
        elif kind == 'EXTENDED':
            add(who, 0, amount, 0, 0)
        elif kind in ENDS and number in taken:
            add(who, 0, 0, now - taken.pop(number)[1], 0)
        elif kind in ENDS and number in asked:
            add(who, 0, 0, 0, now - asked.pop(number))
        elif kind in ENDS and number and ' s used of ' in event['text']:  # taken before the first
            add(who, 1, amount, now - first, 0)
        elif kind == 'RESTARTED' and not number:  # an error of the node: nobody has it any more
            for holder, since in taken.values():
                add(holder, 0, 0, now - since, 0)
            taken.clear()
    for holder, since in taken.values():
        add(holder, 0, 0, last - since, 0)
    print('from %s to %s, in minutes' % (clock(first), clock(last)))
    print('%-14s %5s %7s %7s %7s' % ('name', 'times', 'asked', 'used', 'waited'))
    for who, (times, wanted, used, waited) in sorted(rows.items(), key=lambda row: -row[1][2]):
        spent = (wanted / 60.0, used / 60.0, waited / 60.0)
        print('%-14s %5d %7.1f %7.1f %7.1f' % (who, times, *spent))
    held_for = sum(row[2] for row in rows.values())
    print('free %.1f min of %.1f' % ((last - first - held_for) / 60.0, (last - first) / 60.0))
    return DONE


def status(gateway: Any, words: argparse.Namespace) -> int:
    """Print who has the robot, who waits and the end of the timeline."""
    state = first_state(gateway.listen('state', 'ReservationState'))
    print(
        'robot %s; session %s; %s'
        % (
            STATUS[state['status']],
            'open' if state['session_open'] else 'closed',
            'recording' if state['recording'] else 'not recording',
        )
    )
    if state['above']:
        print('above: ' + ', '.join(state['above']))
    for place, entry in enumerate(entries(state), 0 if state['status'] != FREE else 1):
        label = 'waits for the session'
        if stamp(entry['end']):
            label = 'until ' + clock(stamp(entry['end']))
        elif stamp(entry['start']):
            label = 'from ' + clock(stamp(entry['start']))
        print(
            '%s %d %s: %s; %s; %s'
            % (
                'holder ' if place == 0 else 'queue %d' % place, entry['id'], entry['who'],
                entry['purpose'], 'moves' if entry['moves'] else 'still', label,
            )
        )  # fmt: skip
    if words.events:
        first = -words.events
        print('\n'.join(line(event) for event in Timeline(gateway).news()[first:]))
    return DONE


def session(gateway: Any, words: argparse.Namespace) -> int:
    """Open or close the session of the owner."""
    is_open = words.what == 'open'
    return say(gateway.call('session', 'SetSession', open=is_open, text=words.text))


def on_mine(act: Callable[[Any, argparse.Namespace, int], dict[str, Any]]) -> Any:
    """Return a command that works on the open reservation of the name."""

    def run(gateway: Any, words: argparse.Namespace) -> int:
        """Find the number of the reservation by the name, then call the service."""
        state = first_state(gateway.listen('state', 'ReservationState'))
        number = number_of(state, words.who)
        if number is None:
            print('%s has no open reservation' % words.who)
            return REFUSED
        return say(act(gateway, words, number))

    return run


def act_with_text(name: str) -> Any:
    """Return the command of a service that takes a number and a text."""
    return on_mine(
        lambda gateway, words, number: gateway.call(
            name, 'ReservationCommand', id=number, text=words.text
        )
    )


extend = on_mine(
    lambda gateway, words, number: gateway.call(
        'extend', 'ExtendReservation', id=number, duration=words.duration
    )
)
note = on_mine(
    lambda gateway, words, number: gateway.call(
        'note', 'AddNote', id=number, kind=words.kind, text=words.text
    )
)


def where(added: argparse.ArgumentParser, host: Any, port: Any, robot: Any) -> None:
    """Add the words that tell which robot, with their defaults."""
    added.add_argument('--host', default=host, help='computer of the gateway')
    added.add_argument('--port', type=int, default=port, help='port of the gateway')
    added.add_argument(
        '--robot', '--namespace', dest='namespace', default=robot, help='namespace of the robot'
    )


def parser() -> argparse.ArgumentParser:
    """Return the words of the command."""
    top = argparse.ArgumentParser(prog='reservation', description='Reserve the robot.')
    where(
        top,
        os.environ.get('RESERVATION_HOST', '127.0.0.1'),
        int(os.environ.get('RESERVATION_PORT', '9091')),
        os.environ.get('RESERVATION_NAMESPACE', ''),
    )
    orders = top.add_subparsers(dest='order', required=True)
    name = os.environ.get('RESERVATION_AS')

    def order(word: str, run: Any, told: str, *, who: bool = True) -> argparse.ArgumentParser:
        """Add one order to the command, with its help."""
        added = orders.add_parser(word, help=told, description=told)
        where(added, *[argparse.SUPPRESS] * 3)  # the same words are good after the order
        added.set_defaults(run=run)
        if who:
            added.add_argument('--as', dest='who', default=name, required=name is None)
        return added

    asked = order('reserve', reserve, 'ask the robot, wait for the turn and take it')
    ran = order('run', run_program, 'take the robot, run a program and give the robot back')
    for added in (asked, ran):
        added.add_argument('--for', dest='duration', type=seconds, required=True, metavar='10m')
        added.add_argument('--why', required=True, help='what the robot is needed for')
        added.add_argument('--moves', action='store_true', help='the robot will move')
    ran.add_argument('program', nargs=argparse.REMAINDER, help='after --, with its words')
    order('report', report, 'how the robot was used, by whom', who=False)
    order('watch', watch, 'wait until there is something the holder must know').add_argument(
        '--after', type=int, default=0, help='number of the last event already read'
    )
    order('extend', extend, 'ask more time').add_argument(
        '--for', dest='duration', type=seconds, required=True, metavar='5m'
    )
    written = order('note', note, 'write a line of the timeline')
    written.add_argument('kind', choices=('STEP', 'RESULT', 'ANOMALY'))
    written.add_argument('text')
    for word, service, told, needed in (
        ('release', 'release', 'give the robot back, with the outcome', False),
        ('ask-release', 'ask_release', 'ask the holder to give the robot back', True),
        ('answer', 'answer', 'answer to who asked the release', True),
        ('resume', 'resume', 'go on after a suspension', False),
        ('end', 'end', 'end the reservation of a name, on the word of the owner', True),
        ('allow-stop-release', 'allow_stop_release', 'the owner lets the stop be released', True),
    ):
        added = order(word, act_with_text(service), told)
        if needed:
            added.add_argument('text')
        else:
            added.add_argument('text', nargs='?', default='')
    opened = order('session', session, 'open or close the session of the owner', who=False)
    opened.add_argument('what', choices=('open', 'close'))
    opened.add_argument('text', help='the words of the owner')
    shown = order('status', status, 'who has the robot and who waits', who=False)
    shown.add_argument('--events', type=int, default=0, help='last lines of the timeline')
    return top


def interrupt(number: int, frame: Any) -> None:
    """Turn the end asked by the system into the interruption from the keyboard."""
    raise KeyboardInterrupt


def main(
    arguments: list[str] | None = None, connect: Callable[[str, int, str], Any] = Gateway
) -> int:
    """Run one order; return the exit status."""
    words = parser().parse_args(arguments)
    signal.signal(signal.SIGTERM, interrupt)
    gateway = None
    try:
        gateway = connect(words.host, words.port, words.namespace)
        return int(words.run(gateway, words))
    except NotThereError as error:
        print('the robot is off or not reachable: %s' % error, file=sys.stderr)
        return NOT_THERE
    except NoLibraryError as error:
        print('%s; in a virtual environment: %s' % (error, INSTALL), file=sys.stderr)
        return BROKEN
    except KeyboardInterrupt:
        return REFUSED
    except Exception:
        traceback.print_exc()
        return BROKEN
    finally:
        if gateway is not None:
            gateway.close()


if __name__ == '__main__':
    sys.exit(main())
