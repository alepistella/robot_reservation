# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Rules of the reservation of a robot: a state machine with no ROS inside.

One holder at a time, first come first served, each with a declared time. What
stands above the reservation (a gamepad, a safety program, the stop) is told
to the rules and suspends the holder: the rules can never act on it.

The time is a number of seconds given by the caller at every call, on one
clock that never goes back. The facts are kept as events until they are taken.

A request must have its answer at once, because a ROS service carries it: the
requests of the agents and of the owner change the state themselves, through
`change_machine_state`, in the thread of the ticker. What the time asks is done
by the states.
"""

from dataclasses import asdict
from dataclasses import dataclass
import math
import re
from typing import Any

from robot_reservation import states
from robot_reservation.machine import ErrorPolicy
from robot_reservation.machine import Say
from robot_reservation.machine import StateMachine

# what the others read in the topic of the state
STATUS = {
    states.OFFERED: 'OFFERED',
    states.ACTIVE: 'ACTIVE',
    states.SUSPENDED: 'SUSPENDED',
    states.WAIT_FOR_RESUME: 'SUSPENDED',
}
IN_USE = (states.ACTIVE, states.SUSPENDED, states.WAIT_FOR_RESUME)
STARTING = 'the reservation is starting: ask again'

NOTE_KINDS = ('STEP', 'RESULT', 'ANOMALY')
OWN_ACTS = ('TAKEN', 'EXTENDED', 'ANSWERED', 'RESUMED', *NOTE_KINDS)  # words of the holder
STOP = 'stop'
OWN_STOP_S = 5.0  # a stop seen later than this after the request of the holder is not its own
NAME = re.compile(r'(?=.{1,40}$)[A-Za-z](_?[A-Za-z0-9])*')  # a token of a ROS name


@dataclass
class Limits:
    """Times of the service, in seconds."""

    offer: float  # to take an offer
    warning: float  # before the end of the declared time
    maximum: float  # longest declared time, extensions included
    idle: float = 300.0  # with no act of the holder while somebody waits; 0: never told


@dataclass
class Entry:
    """One reservation. A time of 0 is not known yet."""

    number: int
    who: str
    purpose: str
    moves: bool
    declared: float
    requested: float
    offered: float = 0.0
    start: float = 0.0
    end: float = 0.0
    warned: bool = False
    acted: float = 0.0  # last act of the holder: a command passed, or a word at the desk
    idle_told: bool = False


@dataclass
class Event:
    """One fact of the timeline."""

    time: float
    kind: str
    number: int
    who: str
    text: str


@dataclass
class Answer:
    """Answer to a request: done or refused, with the words."""

    success: bool
    message: str
    number: int = 0
    position: int = 0
    expected_start: float = 0.0


class Reservations(StateMachine):
    """Holder, queue and session of one robot."""

    NAMES = states.RESERVATION_NAMES
    TRANSITIONS = states.RESERVATION_TRANSITIONS

    def __init__(
        self, limits: Limits, reserved_names: tuple[str, ...] = (), say: Say | None = None
    ) -> None:
        """Make the reservations."""
        super().__init__('reservation', ErrorPolicy(), say)
        self.limits = limits
        self.reserved_names = reserved_names
        self.holder: Entry | None = None
        self.queue: list[Entry] = []
        self.session_open = False
        self.recording_asked = False  # by a request, whoever has the robot
        self.recording_of_before = False  # asked before a restart: not known if it goes on
        self.record_sessions = True  # input: a session is recorded from its start to its end
        self.record_reservations = True  # input: a reservation outside a session is recorded
        self.offer_before_session = False  # input: the holder opens the session itself
        self.above: dict[str, str] = {}  # what acts now, and its effect: suspend or busy
        self.hold_offers = False  # input: work of the last holder is still under way
        self._last_id = 0
        self._events: list[Event] = []
        self._stop: bool | None = None  # None until the robot tells it
        self._own_stop: float | None = None  # when the holder asked its own stop
        self._askers: list[str] = []  # who asked the release and has no answer yet
        self._to_restore: tuple[dict[str, Any], float] | None = None  # input, used by SETUP
        self.handlers.update(
            {
                states.OFFERED: self._state_offered,
                states.ACTIVE: self._state_in_use,
                states.SUSPENDED: self._state_in_use,
                states.WAIT_FOR_RESUME: self._state_in_use,
            }
        )

    @property
    def status(self) -> str:
        """Return the state as the others read it."""
        return STATUS.get(self.state, 'FREE')

    # ---- states --------------------------------------------------------------------
    def free(self) -> None:
        """Drop the holder, the queue and the session: after an error nothing passes."""
        self.holder = None
        self.queue = []
        self.session_open = False
        self._own_stop = None
        self._askers = []

    def state_setup(self, now: float) -> None:
        """Go on from what was saved, or start with nobody."""
        saved, self._to_restore = self._to_restore, None
        if saved is not None:
            self._restore(now, *saved)
            return
        if self.last_error:
            self._tell(now, 'RESTARTED', None, 'after an error, with nobody: ' + self.last_error)
            self.last_error = ''
        self.change_machine_state(states.IDLE)

    def state_idle(self, now: float) -> None:
        """Offer the robot to the first of the queue that may have it."""
        self.operational()
        if self.hold_offers or 'busy' in self.above.values():
            return
        for entry in self.queue:
            if not self._waits_for_session(entry):
                self.queue.remove(entry)
                entry.offered = now
                self.holder = entry
                self.change_machine_state(states.OFFERED)
                self._tell(now, 'OFFERED', entry, 'to take in %.0f s' % self.limits.offer)
                return

    def _state_offered(self, now: float) -> None:
        """Wait for who was offered the robot; not for ever."""
        if self.holder is not None and now - self.holder.offered >= self.limits.offer:
            self._close(now, 'NOT_TAKEN', self.holder, 'no answer to the offer')

    def _state_in_use(self, now: float) -> None:
        """Warn before the end of the declared time, and end it."""
        entry = self.holder
        if entry is None:
            raise RuntimeError('in use with no holder')
        left = entry.end - now
        if not entry.warned and left <= min(self.limits.warning, entry.declared / 2.0):
            entry.warned = True
            self._tell(now, 'WARNED', entry, '%.0f s left' % max(0.0, left))
        if left <= 0.0:
            self._close(now, 'EXPIRED', entry, 'the declared time is over')
            return
        silent = now - entry.acted
        if (
            self.limits.idle > 0.0
            and self.state == states.ACTIVE  # a holder that is suspended cannot act
            and self.queue
            and not entry.idle_told
            and silent >= self.limits.idle
        ):
            entry.idle_told = True
            self._tell(
                now,
                'WARNED',
                entry,
                'nothing from you for %.0f s and %s waits: release if you have finished'
                % (silent, self.queue[0].who),
            )

    def acted(self, now: float, who: str) -> None:
        """Take note that the holder did something: its silence starts again."""
        if self.has_robot(who) and self.holder is not None:
            self.holder.acted = now
            self.holder.idle_told = False

    # ---- requests of the agents ----------------------------------------------------
    def request(self, now: float, who: str, purpose: str, seconds: float, moves: bool) -> Answer:
        """Put a request in the queue, or say why not."""
        if not self.ready:
            return Answer(False, STARTING)
        if not NAME.fullmatch(who) or who in self.reserved_names:
            return Answer(False, 'the name %r cannot be the name of a channel' % who)
        if not purpose.strip():
            return Answer(False, 'the purpose is missing')
        if not math.isfinite(seconds) or seconds <= 0.0:
            return Answer(False, 'the duration must be a number of seconds above zero')
        if seconds > self.limits.maximum:
            return Answer(False, 'the maximum duration is %.0f s' % self.limits.maximum)
        for entry in self._all():
            if entry.who == who:
                return Answer(False, '%s already has the reservation %d' % (who, entry.number))
        self._last_id += 1
        entry = Entry(self._last_id, who, purpose.strip(), moves, seconds, now)
        self.queue.append(entry)
        self._tell(
            now,
            'ASKED',
            entry,
            '%s; %.0f s; %s' % (entry.purpose, seconds, 'moves' if moves else 'still'),
        )
        self.loop_manager(now)  # a free robot is offered at once
        if self.holder is entry:
            return Answer(True, 'offered: take it', entry.number, 0, now)
        position = self.queue.index(entry) + 1
        message = 'number %d in the queue' % position
        if self._waits_for_session(entry):
            message += '; motion waits for the session, that the owner opens with: '
            message += 'reservation session open "go"'
        return Answer(True, message, entry.number, position, self.expected_start(now, entry))

    def take(self, now: float, number: int) -> Answer:
        """Take the robot that was offered."""
        entry = self._find(number)
        if entry is None:
            return self._unknown(number)
        if entry is not self.holder:
            return Answer(False, 'not offered yet: in the queue')
        if self.state != states.OFFERED:
            return Answer(False, 'already taken')
        entry.start = now
        entry.end = now + entry.declared
        self._go(now, states.ACTIVE)
        self._tell(now, 'TAKEN', entry, 'for %.0f s' % entry.declared)
        names = self._suspending()
        if names:
            self._suspend(now, names)
            return Answer(True, 'yours, suspended: %s' % names, entry.number)
        return Answer(True, 'yours', entry.number)

    def release(self, now: float, number: int, outcome: str) -> Answer:
        """Give the robot back with the outcome, or leave the queue or the offer."""
        entry = self._find(number)
        if entry is None:
            return self._unknown(number)
        if entry is self.holder and self.state != states.OFFERED:
            if not outcome.strip():
                return Answer(False, 'the outcome is missing: say how it went')
            self._close(now, 'RELEASED', entry, outcome.strip())
        else:
            self._close(now, 'CANCELLED', entry, outcome.strip())
        return Answer(True, 'released', number)

    def extend(self, now: float, number: int, seconds: float) -> Answer:
        """Give more time to the holder."""
        entry = self._holding(number)
        if entry is None:
            return self._not_holding(number)
        if not math.isfinite(seconds) or seconds <= 0.0:
            return Answer(False, 'the duration must be a number of seconds above zero')
        if entry.declared + seconds > self.limits.maximum:
            return Answer(False, 'the maximum duration is %.0f s' % self.limits.maximum)
        entry.declared += seconds
        entry.end += seconds
        entry.warned = False
        self._tell(now, 'EXTENDED', entry, '%.0f s more' % seconds)
        return Answer(True, 'extended', number)

    def ask_release(self, now: float, number: int, reason: str) -> Answer:
        """Ask the holder, on behalf of one in the queue, to give the robot back."""
        entry = self._find(number)
        if entry is None:
            return self._unknown(number)
        if entry is self.holder:
            return Answer(False, 'the robot is already yours')
        if self.holder is None:
            return Answer(False, 'nobody has the robot')
        if not reason.strip():
            return Answer(False, 'the reason is missing')
        if entry.who not in self._askers:
            self._askers.append(entry.who)
        self._tell(now, 'RELEASE_ASKED', self.holder, '%s: %s' % (entry.who, reason.strip()))
        return Answer(True, '%s was told' % self.holder.who, number)

    def answer(self, now: float, number: int, text: str) -> Answer:
        """Answer, as the holder, to who asked the release."""
        if self._askers and text.strip():
            text = 'to %s: %s' % (', '.join(self._askers), text.strip())
        answer = self._write(now, number, 'ANSWERED', text)
        if answer.success:
            self._askers = []
        return answer

    def note(self, now: float, number: int, kind: str, text: str) -> Answer:
        """Write a line of the timeline as the holder."""
        if kind not in NOTE_KINDS:
            return Answer(False, 'the kind is one of ' + ', '.join(NOTE_KINDS))
        return self._write(now, number, kind, text)

    def resume(self, now: float, number: int, text: str) -> Answer:
        """Let the commands of the holder pass again after a suspension."""
        entry = self._holding(number)
        if entry is None:
            return self._not_holding(number)
        if self.state == states.SUSPENDED:
            return Answer(False, 'still acting: %s' % self._suspending())
        if self.state != states.WAIT_FOR_RESUME:
            return Answer(False, 'not suspended')
        self._go(now, states.ACTIVE)
        self._tell(now, 'RESUMED', entry, text.strip())
        return Answer(True, 'resumed', number)

    # ---- the owner -----------------------------------------------------------------
    def set_session(self, now: float, is_open: bool, words: str) -> Answer:
        """Open or close the session in which the robot may move."""
        if not self.ready:
            return Answer(False, STARTING)
        if not words.strip():
            return Answer(False, 'the words of the owner are missing')
        if is_open == self.session_open:
            return Answer(False, 'the session is already %s' % ('open' if is_open else 'closed'))
        self.session_open = is_open
        kind = 'SESSION_OPENED' if is_open else 'SESSION_CLOSED'
        self._tell(now, kind, None, words.strip())
        if not is_open and self.holder is not None and self.holder.moves:
            self._close(now, 'ENDED', self.holder, 'session closed')
        return Answer(True, 'session %s' % ('open' if is_open else 'closed'))

    def set_recording(self, now: float, asked: bool) -> Answer:
        """Start or end a recording that needs no reservation and makes nobody wait."""
        if not self.ready:
            return Answer(False, STARTING)
        if not self.recording_of_before:  # else who asks now asks anew
            if asked and self.recording_wanted:
                return Answer(False, 'something is recorded already')
            if asked == self.recording_asked:
                return Answer(False, 'no recording was asked')
        self.recording_asked = asked
        self.recording_of_before = False
        kind = 'RECORDING_ASKED' if asked else 'RECORDING_END_ASKED'
        self._tell(now, kind, None, 'by the service record')
        return Answer(True, 'recording asked' if asked else 'end of the recording asked')

    def end(self, now: float, number: int, reason: str) -> Answer:
        """End any reservation on the word of the owner."""
        entry = self._find(number)
        if entry is None:
            return self._unknown(number)
        if not reason.strip():
            return Answer(False, 'the reason is missing')
        self._close(now, 'ENDED', entry, reason.strip())
        return Answer(True, 'ended', number)

    def allow_stop_release(self, now: float, number: int, words: str) -> Answer:
        """Let the holder release a stop set from above, on the word of the owner."""
        entry = self._holding(number)
        if entry is None:
            return self._not_holding(number)
        if STOP not in self.above:
            return Answer(False, 'there is no stop from above')
        if not words.strip():
            return Answer(False, 'the words of the owner are missing')
        del self.above[STOP]
        self._tell(now, 'STOP_RELEASE_ALLOWED', entry, words.strip())
        self._clear(now)
        return Answer(True, 'the stop may be released', number)

    # ---- who stands above ----------------------------------------------------------
    def set_above(self, now: float, name: str, acting: bool, effect: str = 'suspend') -> None:
        """Take the news that something above the reservation acts, or no longer does."""
        if acting == (name in self.above):
            return
        if not acting:
            del self.above[name]
            self._tell(now, 'ABOVE', self.holder, '%s ended' % name)
            self._clear(now)
            return
        self.above[name] = effect
        self._tell(now, 'ABOVE', self.holder, '%s acts' % name)
        if effect == 'suspend' and self.state == states.ACTIVE:
            self._suspend(now, name)
        elif effect == 'suspend' and self.state == states.WAIT_FOR_RESUME:
            self._go(now, states.SUSPENDED)

    def set_stop(self, now: float, is_set: bool) -> None:
        """
        Take the state of the stop of the robot.

        A stop that comes while the rules look is from above, unless the holder
        has just asked it. The one found at the start belongs to nobody.
        """
        before, self._stop = self._stop, is_set
        if not is_set:
            if before:  # released: a request of before covers no later stop
                self._own_stop = None
            self.set_above(now, STOP, False)
        elif before is False:
            own = self._own_stop is not None and now - self._own_stop <= OWN_STOP_S
            if not own:
                self.set_above(now, STOP, True)

    def own_stop(self, now: float, who: str) -> None:
        """Note that a stop may follow what this name is asking, if it has the robot."""
        if self.state == states.ACTIVE and self.holder is not None and self.holder.who == who:
            self._own_stop = now

    def no_own_stop(self, asked: float) -> None:
        """Note that what was asked at a time was not done; a stop asked later is still its own."""
        if self._own_stop == asked:
            self._own_stop = None

    def stop_release_refusal(self) -> str | None:
        """Return why the holder may not release the stop, None when it may."""
        if STOP in self.above:
            return (
                'not passed: this stop was not asked by the holder; it is released on the'
                ' robot itself, or here after the owner allows it (allow_stop_release)'
            )
        return None

    def has_robot(self, who: str) -> bool:
        """Return whether this name has taken the robot."""
        taken = self.state not in (states.IDLE, states.OFFERED)
        return taken and self.holder is not None and self.holder.who == who

    # ---- what passes ---------------------------------------------------------------
    def refusal(self, who: str, moves: bool) -> str | None:
        """Return why a command of this name does not pass, None when it passes."""
        if self.holder is None:
            return 'not passed: %s has no reservation' % who
        if self.holder.who != who:
            return 'not passed: the robot is reserved by %s' % self.holder.who
        if self.state == states.OFFERED:
            return 'not passed: the offer has not been taken'
        if self.state != states.ACTIVE:
            return 'not passed: suspended, %s' % (self._suspending() or 'resume to go on')
        if moves and not self.holder.moves:
            return 'not passed: the reservation says that the robot stays still'
        if moves and not self.session_open:
            return 'not passed: no session is open'
        return None

    @property
    def recording_wanted(self) -> bool:
        """Return whether there is, or is about to be, something to record."""
        if self.recording_asked or (self.record_sessions and self.session_open):
            return True
        return self.record_reservations and (
            self.holder is not None
            or any(not self._waits_for_session(entry) for entry in self.queue)
        )

    def expected_start(self, now: float, wanted: Entry) -> float:
        """Return when an entry of the queue should start, 0 when it waits for the session."""
        if self._waits_for_session(wanted):
            return 0.0
        time = now
        if self.holder is not None:
            time = self.holder.end if self.holder.end else now + self.holder.declared
        for entry in self.queue:
            if entry is wanted:
                break
            if not self._waits_for_session(entry):  # the others are passed over
                time += entry.declared
        return time

    def take_events(self) -> list[Event]:
        """Return the events told since the last call."""
        events, self._events = self._events, []
        return events

    # ---- restart -------------------------------------------------------------------
    def saved(self, now: float) -> dict[str, Any]:
        """Return what a restart must not lose, ready for JSON."""
        return {
            'time': now,
            'last_id': self._last_id,
            'session_open': self.session_open,
            'recording_asked': self.recording_asked,
            'state': self.state,
            'holder': asdict(self.holder) if self.holder is not None else None,
            'queue': [asdict(entry) for entry in self.queue],
            'stop_from_above': STOP in self.above,
            'stop': self._stop,
        }

    def restore(self, saved: dict[str, Any], passed: float) -> None:
        """Give what was saved some seconds ago, before the first call of the ticker."""
        self._to_restore = saved, passed

    def _restore(self, now: float, saved: dict[str, Any], passed: float) -> None:
        """
        Go on from what was saved; an offer in course starts again.

        The clock may have started again as well: the times are moved to the new one.
        """
        state = int(saved['state'])
        self._last_id = int(saved['last_id'])
        self.session_open = bool(saved['session_open'])
        # a file of a version before this one has no such line
        self.recording_asked = bool(saved.get('recording_asked', False))
        self.recording_of_before = self.recording_asked
        self.queue = [Entry(**entry) for entry in saved['queue']]
        self.holder = Entry(**saved['holder']) if saved['holder'] is not None else None
        if (self.holder is not None) != (state in STATUS):
            raise ValueError('state %d does not go with its holder' % state)
        moved = now - passed - float(saved['time'])
        for entry in self._all():
            for name in ('requested', 'offered', 'start', 'end'):
                if getattr(entry, name):
                    setattr(entry, name, getattr(entry, name) + moved)
        if self.holder is not None:
            self.holder.offered = now
            # what it did last is not all saved: its silence starts again
            self.holder.acted, self.holder.idle_told = now, False
            # a stop that comes in between is from above; with no holder it is nobody's
            self._stop = saved['stop']
        else:
            state = states.IDLE
        if saved['stop_from_above']:
            self.above[STOP] = 'suspend'
        if state == states.SUSPENDED and not self._suspending():
            state = states.WAIT_FOR_RESUME  # who acted tells it again if it still does
        self._tell(now, 'RESTARTED', self.holder, 'the service started again')
        self.change_machine_state(state)

    # ---- inside --------------------------------------------------------------------
    def _go(self, now: float, state: int) -> None:
        """Change the state at the time of a request."""
        self._now = now
        self.change_machine_state(state)

    def _waits_for_session(self, entry: Entry) -> bool:
        """Return whether this entry is passed over until a session is open."""
        return entry.moves and not self.session_open and not self.offer_before_session

    def _all(self) -> list[Entry]:
        """Return the holder and the queue."""
        return ([self.holder] if self.holder is not None else []) + self.queue

    def _find(self, number: int) -> Entry | None:
        """Return the open reservation with this number."""
        return next((entry for entry in self._all() if entry.number == number), None)

    def _holding(self, number: int) -> Entry | None:
        """Return the reservation if it has the robot and took it."""
        held = self.holder is not None and self.holder.number == number
        return self.holder if held and self.state in IN_USE else None

    def _unknown(self, number: int) -> Answer:
        """Return the refusal for a number that is not open."""
        return Answer(False, 'there is no open reservation %d' % number)

    def _not_holding(self, number: int) -> Answer:
        """Return the refusal for a number that does not have the robot."""
        return Answer(False, 'the reservation %d does not have the robot' % number)

    def _suspending(self) -> str:
        """Return the names of what suspends now."""
        return ', '.join(name for name, effect in self.above.items() if effect == 'suspend')

    def _suspend(self, now: float, name: str) -> None:
        """Hold the commands of the holder."""
        self._go(now, states.SUSPENDED)
        self._tell(now, 'SUSPENDED', self.holder, name)

    def _clear(self, now: float) -> None:
        """Tell the holder when nothing suspends it any more."""
        if self.state == states.SUSPENDED and not self._suspending():
            self._go(now, states.WAIT_FOR_RESUME)
            self._tell(now, 'CLEARED', self.holder, 'resume to go on')

    def _write(self, now: float, number: int, kind: str, text: str) -> Answer:
        """Write an event of the holder."""
        entry = self._holding(number)
        if entry is None:
            return self._not_holding(number)
        if not text.strip():
            return Answer(False, 'the text is missing')
        self._tell(now, kind, entry, text.strip())
        return Answer(True, 'written', number)

    def _close(self, now: float, kind: str, entry: Entry, text: str) -> None:
        """End a reservation, wherever it is."""
        if entry is self.holder:
            self.holder = None
            self._go(now, states.IDLE)
            self._own_stop = None
            self._askers = []
        else:
            self.queue.remove(entry)
        if entry.start:  # it took the robot
            text += ' (%.0f s used of %.0f s)' % (now - entry.start, entry.declared)
        self._tell(now, kind, entry, text)

    def _tell(self, now: float, kind: str, entry: Entry | None, text: str) -> None:
        """Add an event to the timeline."""
        number, who = (entry.number, entry.who) if entry is not None else (0, '')
        if entry is not None and kind in OWN_ACTS:
            entry.acted, entry.idle_told = now, False
        self._events.append(Event(now, kind, number, who, text))
