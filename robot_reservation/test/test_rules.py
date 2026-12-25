# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Unit tests of the rules of the reservation: no ROS, the time is given by the test."""

import json

import pytest

from robot_reservation.rules import Limits
from robot_reservation.rules import Reservations

LIMITS = Limits(offer=10.0, warning=60.0, maximum=3600.0, idle=0.0)


class Desk:
    """The rules with a clock of the test and the events they told."""

    def __init__(self) -> None:
        """Make the desk."""
        self.now = 1000.0
        self.events: list = []
        self.rules = Reservations(LIMITS)
        self.go()

    def go(self, seconds: float = 0.0) -> list[str]:
        """Let the time pass, run the rules and return the kinds of the new events."""
        self.now += seconds
        for _ in range(3):  # a machine does one state for each call
            self.rules.loop_manager(self.now)
        return self.kinds()

    def kinds(self) -> list[str]:
        """Take the new events and return their kinds."""
        new = self.rules.take_events()
        self.events += new
        return [event.kind for event in new]

    def ask(self, who: str, seconds: float = 600.0, moves: bool = False) -> int:
        """Ask a reservation that must be accepted; return its number."""
        answer = self.rules.request(self.now, who, 'a test of ' + who, seconds, moves)
        assert answer.success, answer.message
        self.go()
        return answer.number

    def hold(self, who: str, seconds: float = 600.0, moves: bool = False) -> int:
        """Ask and take the robot."""
        number = self.ask(who, seconds, moves)
        assert self.rules.take(self.now, number).success
        self.kinds()
        return number


@pytest.fixture
def desk() -> Desk:
    """Return a new desk with nobody at it."""
    return Desk()


# ---- request -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ('who', 'purpose', 'seconds', 'cause'),
    [
        ('', 'x', 60.0, 'name'),
        ('5a', 'x', 60.0, 'name'),
        ('a/b', 'x', 60.0, 'name'),
        ('a__b', 'x', 60.0, 'name'),
        ('state', 'x', 60.0, 'name'),
        ('a' * 41, 'x', 60.0, 'name'),
        ('alfa', '  ', 60.0, 'purpose'),
        ('alfa', 'x', 0.0, 'duration'),
        ('alfa', 'x', -1.0, 'duration'),
        ('alfa', 'x', float('nan'), 'duration'),
        ('alfa', 'x', float('inf'), 'duration'),
        ('alfa', 'x', 3600.1, 'maximum'),
    ],
)
@pytest.mark.req('RES-001')
def test_request_refused_with_its_cause(
    desk: Desk, who: str, purpose: str, seconds: float, cause: str
) -> None:
    """A request that lacks something is refused and says what."""
    rules = Reservations(LIMITS, reserved_names=('state',))
    for _ in range(2):
        rules.loop_manager(0.0)
    answer = rules.request(0.0, who, purpose, seconds, False)
    assert not answer.success
    assert cause in answer.message
    assert rules.take_events() == []


@pytest.mark.req('RES-002')
def test_one_request_for_each_name(desk: Desk) -> None:
    """Who waits or holds cannot ask twice."""
    desk.ask('alfa')
    answer = desk.rules.request(desk.now, 'alfa', 'again', 60.0, False)
    assert not answer.success
    assert 'already' in answer.message


@pytest.mark.req('RES-083')
def test_numbers_are_never_used_twice(desk: Desk) -> None:
    """A new reservation has a new number, also after the end of the others."""
    first = desk.hold('alfa')
    desk.rules.release(desk.now, first, 'done')
    assert desk.ask('alfa') == first + 1


@pytest.mark.req('RES-084')
def test_position_and_expected_start(desk: Desk) -> None:
    """The answer says the place and when, from the declared times."""
    desk.hold('alfa', 600.0)
    second = desk.rules.request(desk.now, 'beta', 'x', 300.0, False)
    third = desk.rules.request(desk.now, 'gamma', 'x', 60.0, False)
    assert (second.position, third.position) == (1, 2)
    assert second.expected_start == pytest.approx(desk.now + 600.0)
    assert third.expected_start == pytest.approx(desk.now + 900.0)


# ---- offer, take, queue ------------------------------------------------------------


@pytest.mark.req('RES-004')
def test_free_robot_is_offered_and_taken(desk: Desk) -> None:
    """The declared time starts when the offer is taken."""
    number = desk.ask('alfa', 600.0)
    assert desk.rules.status == 'OFFERED'
    assert desk.rules.refusal('alfa', False) is not None
    desk.go(5.0)
    assert desk.rules.take(desk.now, number).success
    assert desk.rules.status == 'ACTIVE'
    assert desk.rules.holder.end == pytest.approx(desk.now + 600.0)
    assert desk.rules.refusal('alfa', False) is None


@pytest.mark.req('RES-085')
def test_offer_not_taken_goes_to_the_next(desk: Desk) -> None:
    """A thread that is gone does not hold the robot."""
    first = desk.ask('alfa')
    second = desk.ask('beta')
    assert desk.go(10.0) == ['NOT_TAKEN', 'OFFERED']
    assert desk.rules.holder.number == second
    assert not desk.rules.take(desk.now, first).success


@pytest.mark.req('RES-003')
def test_queue_is_first_come_first_served(desk: Desk) -> None:
    """The robot goes to who asked before."""
    numbers = [desk.hold('alfa'), desk.ask('beta'), desk.ask('gamma')]
    order = []
    for number in numbers:
        order.append(desk.rules.holder.who)
        desk.rules.take(desk.now, number)
        assert desk.rules.release(desk.now, number, 'done').success
        desk.go()
    assert order == ['alfa', 'beta', 'gamma']
    assert desk.rules.status == 'FREE'


@pytest.mark.req('RES-004')
def test_only_the_offered_one_takes(desk: Desk) -> None:
    """Who is in the queue cannot take, nor who already took, nor nobody."""
    first = desk.ask('alfa')
    second = desk.ask('beta')
    assert 'queue' in desk.rules.take(desk.now, second).message
    assert desk.rules.take(desk.now, first).success
    assert not desk.rules.take(desk.now, first).success
    assert not desk.rules.take(desk.now, 99).success


@pytest.mark.req('RES-005')
def test_no_offer_while_the_robot_is_busy(desk: Desk) -> None:
    """Work that goes on after its order holds the next offer."""
    desk.rules.set_above(desk.now, 'settings', True, 'busy')
    desk.ask('alfa')
    assert desk.rules.status == 'FREE'
    desk.kinds()
    desk.rules.set_above(desk.now, 'settings', False, 'busy')
    assert desk.go() == ['ABOVE', 'OFFERED']


@pytest.mark.req('RES-005')
def test_no_offer_while_the_caller_holds(desk: Desk) -> None:
    """A service of the last holder still under way holds the next offer."""
    desk.rules.hold_offers = True
    desk.ask('alfa')
    assert desk.rules.status == 'FREE'
    desk.rules.hold_offers = False
    assert desk.go() == ['OFFERED']


@pytest.mark.req('RES-005')
def test_busy_does_not_suspend(desk: Desk) -> None:
    """The work asked by the holder does not suspend it."""
    desk.hold('alfa')
    desk.rules.set_above(desk.now, 'calibration', True, 'busy')
    assert desk.rules.status == 'ACTIVE'


# ---- session of the owner ----------------------------------------------------------


@pytest.mark.req('RES-020')
def test_motion_waits_for_the_session(desk: Desk) -> None:
    """With the session closed only who does not move the robot is offered it."""
    moving = desk.ask('alfa', moves=True)
    still = desk.ask('beta')
    assert desk.rules.holder.number == still
    desk.rules.take(desk.now, still)
    desk.rules.release(desk.now, still, 'done')
    desk.go()
    assert desk.rules.status == 'FREE'
    assert desk.rules.set_session(desk.now, True, 'go, I am here').success
    assert desk.go() == ['SESSION_OPENED', 'OFFERED']
    assert desk.rules.holder.number == moving


@pytest.mark.req('RES-020', 'RES-112', 'RES-113')
def test_motion_keeps_its_place_and_waits_with_the_robot(desk: Desk) -> None:
    """Where the holder opens the session, who asked first is first, and stays still until then."""
    desk.rules.offer_before_session = True
    first = desk.ask('alfa', moves=True)
    desk.ask('beta')
    assert desk.rules.holder.number == first
    assert desk.rules.take(desk.now, first).success
    assert 'no session' in desk.rules.refusal('alfa', True)
    assert desk.rules.refusal('alfa', False) is None
    assert desk.rules.set_session(desk.now, True, 'go').success
    assert desk.rules.refusal('alfa', True) is None
    desk.rules.set_session(desk.now, False, 'enough')
    desk.go()
    assert desk.rules.holder.who == 'beta'


@pytest.mark.req('RES-112')
def test_motion_in_the_queue_is_told_when_it_starts(desk: Desk) -> None:
    """With its place kept, who moves has an expected start, and counts for the ones behind."""
    desk.rules.offer_before_session = True
    desk.hold('alfa', 100.0)
    answer = desk.rules.request(desk.now, 'beta', 'x', 200.0, True)
    assert 'session' not in answer.message
    assert desk.rules.request(desk.now, 'gamma', 'x', 60.0, False).success
    beta, gamma = desk.rules.queue
    assert desk.rules.expected_start(desk.now, beta) == desk.now + 100.0
    assert desk.rules.expected_start(desk.now, gamma) == desk.now + 300.0


@pytest.mark.req('RES-052', 'RES-112')
def test_motion_is_recorded_from_the_offer_as_the_others(desk: Desk) -> None:
    """Who moves and keeps its place has its file asked before the offer, not after."""
    desk.rules.request(desk.now, 'alfa', 'x', 60.0, True)
    assert desk.rules.holder is None
    assert not desk.rules.recording_wanted  # passed over: nothing is about to be recorded
    desk.rules.offer_before_session = True
    assert desk.rules.recording_wanted


@pytest.mark.req('RES-020')
def test_session_needs_the_words_of_the_owner(desk: Desk) -> None:
    """Opening and closing are written with the words, and only once."""
    assert not desk.rules.set_session(desk.now, True, ' ').success
    assert desk.rules.set_session(desk.now, True, 'go').success
    assert not desk.rules.set_session(desk.now, True, 'go').success


@pytest.mark.req('RES-087')
def test_closing_the_session_ends_who_moves(desk: Desk) -> None:
    """The reservation with motion ends with the session; one without goes on."""
    desk.rules.set_session(desk.now, True, 'go')
    desk.hold('alfa', moves=True)
    desk.rules.set_session(desk.now, False, 'enough')
    assert desk.go() == ['SESSION_CLOSED', 'ENDED']
    desk.rules.set_session(desk.now, True, 'go')
    desk.hold('beta')
    desk.rules.set_session(desk.now, False, 'enough')
    desk.go()
    assert desk.rules.holder.who == 'beta'


@pytest.mark.req('RES-031')
def test_no_motion_without_declaring_it(desk: Desk) -> None:
    """Who said that the robot stays still cannot move it."""
    desk.rules.set_session(desk.now, True, 'go')
    desk.hold('alfa', moves=False)
    assert desk.rules.refusal('alfa', False) is None
    assert 'still' in desk.rules.refusal('alfa', True)


# ---- commands of the others --------------------------------------------------------


@pytest.mark.req('RES-088')
def test_refusal_says_who_has_the_robot(desk: Desk) -> None:
    """A command of who waits, or of who never asked, is refused with the reason."""
    assert 'no reservation' in desk.rules.refusal('beta', False)
    desk.hold('alfa')
    desk.ask('beta')
    for who in ('beta', 'gamma'):
        assert 'alfa' in desk.rules.refusal(who, False)


# ---- end of the time, more time ----------------------------------------------------


@pytest.mark.req('RES-010', 'RES-011')
def test_warning_then_end_of_the_time(desk: Desk) -> None:
    """The holder is warned once, then the time ends and the next one is offered."""
    desk.hold('alfa', 600.0)
    desk.ask('beta')
    desk.kinds()
    assert desk.go(539.0) == []
    assert desk.go(1.0) == ['WARNED']
    assert desk.go(30.0) == []
    assert desk.go(30.0) == ['EXPIRED', 'OFFERED']
    assert desk.rules.holder.who == 'beta'
    assert desk.rules.refusal('alfa', False) is not None


@pytest.mark.req('RES-010')
def test_a_short_reservation_is_warned_at_its_half(desk: Desk) -> None:
    """A time shorter than two warnings is warned at its half and not at its start."""
    desk.hold('alfa', 60.0)
    assert desk.go(29.0) == []
    assert desk.go(1.0) == ['WARNED']


@pytest.mark.req('RES-101')
def test_a_silent_holder_is_told_when_somebody_waits(desk: Desk) -> None:
    """A holder that does nothing while another waits is told once for each silence."""
    desk.rules.limits = Limits(offer=10.0, warning=60.0, maximum=3600.0, idle=300.0)
    number = desk.hold('alfa', 3000.0)
    assert desk.go(400.0) == []  # nobody waits: silence is its own business
    desk.ask('beta')
    assert desk.events[-1].kind == 'WARNED'  # told as soon as somebody waits
    assert 'beta waits' in desk.events[-1].text
    assert desk.go(400.0) == []  # told once
    desk.rules.acted(desk.now, 'beta')  # only the holder ends its own silence
    assert desk.go(1.0) == []
    desk.rules.acted(desk.now, 'alfa')  # a command of the holder passed
    assert desk.go(299.0) == []
    assert desk.go(1.0) == ['WARNED']
    assert desk.rules.note(desk.now, number, 'STEP', 'still measuring').success
    assert desk.go(299.0) == ['STEP']
    assert desk.go(1.0) == ['WARNED']
    assert desk.rules.holder.who == 'alfa'  # told, never ended for it


@pytest.mark.req('RES-101')
def test_no_word_on_silence_when_switched_off_or_suspended(desk: Desk) -> None:
    """With an idle time of zero nothing is told; a suspended holder cannot act."""
    desk.hold('alfa', 3000.0)
    desk.ask('beta')
    desk.kinds()
    assert desk.go(1000.0) == []
    desk.rules.limits = Limits(offer=10.0, warning=60.0, maximum=3600.0, idle=300.0)
    desk.rules.set_above(desk.now, 'gamepad', True)
    assert desk.go(1.0) == ['ABOVE', 'SUSPENDED']
    assert desk.go(400.0) == []


@pytest.mark.req('RES-104')
def test_the_end_tells_the_time_used_and_the_time_asked(desk: Desk) -> None:
    """Whoever took the robot; one that never had it used nothing."""
    number = desk.hold('alfa', 600.0)
    waiting = desk.ask('beta')
    assert desk.rules.extend(desk.now, number, 60.0).success
    desk.go(90.0)
    assert desk.rules.release(desk.now, number, 'done').success
    desk.kinds()
    assert desk.events[-1].text == 'done (90 s used of 660 s)'
    desk.rules.release(desk.now, waiting, 'no need')
    desk.kinds()
    assert desk.events[-1].text == 'no need'
    desk.hold('gamma', 100.0)
    desk.go(100.0)
    assert desk.events[-1].text == 'the declared time is over (100 s used of 100 s)'


@pytest.mark.req('RES-012')
def test_extension(desk: Desk) -> None:
    """More time moves the end, brings a new warning and is refused above the maximum."""
    number = desk.hold('alfa', 600.0)
    desk.go(590.0)
    assert desk.rules.extend(desk.now, number, 300.0).success
    assert desk.kinds() == ['EXTENDED']
    assert desk.go(20.0) == []
    assert desk.go(230.0) == ['WARNED']
    assert not desk.rules.extend(desk.now, number, 0.0).success
    assert 'maximum' in desk.rules.extend(desk.now, number, 3000.0).message
    assert not desk.rules.extend(desk.now, number + 1, 10.0).success


# ---- release, request of release ---------------------------------------------------


@pytest.mark.req('RES-014')
def test_release_needs_the_outcome(desk: Desk) -> None:
    """Who had the robot says how it went."""
    number = desk.hold('alfa')
    assert 'outcome' in desk.rules.release(desk.now, number, '').message
    assert desk.rules.release(desk.now, number, '5 runs, all good').success
    assert desk.kinds() == ['RELEASED']
    assert desk.events[-1].text.startswith('5 runs, all good')
    assert not desk.rules.release(desk.now, number, 'again').success
    assert not desk.rules.ask_release(desk.now, number, 'x').success


@pytest.mark.req('RES-084', 'RES-088')
def test_offered_is_refused_to_others_and_expected(desk: Desk) -> None:
    """While an offer waits, nothing passes and the next start is computed."""
    desk.ask('alfa', 600.0)
    assert 'offer' in desk.rules.refusal('alfa', False)
    answer = desk.rules.request(desk.now, 'beta', 'x', 60.0, False)
    assert answer.expected_start == pytest.approx(desk.now + 600.0)


@pytest.mark.req('RES-006')
def test_who_waits_can_leave_the_queue(desk: Desk) -> None:
    """Leaving the queue, or an offer, needs no outcome."""
    desk.hold('alfa')
    waiting = desk.ask('beta')
    desk.kinds()
    assert desk.rules.release(desk.now, waiting, '').success
    assert desk.kinds() == ['CANCELLED']
    assert desk.rules.queue == []


@pytest.mark.req('RES-006')
def test_offer_refused(desk: Desk) -> None:
    """Who is offered the robot can say no."""
    number = desk.ask('alfa')
    assert desk.rules.release(desk.now, number, '').success
    assert desk.kinds()[-1] == 'CANCELLED'
    assert desk.rules.status == 'FREE'


@pytest.mark.req('RES-013', 'RES-086')
def test_release_asked_and_answered(desk: Desk) -> None:
    """Who waits asks, the holder answers; silence does not cut the declared time."""
    holder = desk.hold('alfa', 600.0)
    waiting = desk.ask('beta')
    desk.kinds()
    assert not desk.rules.ask_release(desk.now, holder, 'me').success
    assert not desk.rules.ask_release(desk.now, waiting, '').success
    assert desk.rules.ask_release(desk.now, waiting, 'only 1 minute').success
    assert desk.kinds() == ['RELEASE_ASKED']
    assert desk.events[-1].number == holder
    assert 'beta' in desk.events[-1].text
    assert desk.go(500.0) == []
    assert desk.rules.answer(desk.now, holder, 'still 2 minutes').success
    assert desk.kinds() == ['ANSWERED']
    assert not desk.rules.answer(desk.now, waiting, 'x').success
    assert not desk.rules.answer(desk.now, holder, '').success


@pytest.mark.req('RES-013')
def test_release_asked_with_nobody_there(desk: Desk) -> None:
    """There is nobody to ask when the robot is free."""
    waiting = desk.ask('alfa', moves=True)
    assert not desk.rules.ask_release(desk.now, waiting, 'please').success


@pytest.mark.req('RES-021')
def test_owner_ends_any_reservation(desk: Desk) -> None:
    """The owner ends who holds and who waits, with a reason."""
    holder = desk.hold('alfa')
    waiting = desk.ask('beta')
    desk.kinds()
    assert not desk.rules.end(desk.now, holder, '').success
    assert desk.rules.end(desk.now, waiting, 'not today').success
    assert desk.rules.end(desk.now, holder, 'I need it').success
    assert desk.go() == ['ENDED', 'ENDED']
    assert desk.rules.status == 'FREE'
    assert not desk.rules.end(desk.now, 99, 'x').success


# ---- notes -------------------------------------------------------------------------


@pytest.mark.req('RES-051')
def test_notes_of_the_holder(desk: Desk) -> None:
    """The holder writes the timeline; the others and the wrong kinds are refused."""
    holder = desk.hold('alfa')
    waiting = desk.ask('beta')
    desk.kinds()
    assert desk.rules.note(desk.now, holder, 'STEP', 'run 1 of 5').success
    assert desk.kinds() == ['STEP']
    assert not desk.rules.note(desk.now, holder, 'EXPIRED', 'x').success
    assert not desk.rules.note(desk.now, holder, 'STEP', ' ').success
    assert not desk.rules.note(desk.now, waiting, 'STEP', 'x').success


# ---- who stands above --------------------------------------------------------------


@pytest.mark.req('RES-041', 'RES-089')
def test_gamepad_suspends_until_the_holder_goes_on(desk: Desk) -> None:
    """The commands pass again only after the holder says so, with nobody above."""
    number = desk.hold('alfa')
    desk.rules.set_above(desk.now, 'gamepad', True)
    assert desk.kinds() == ['ABOVE', 'SUSPENDED']
    assert desk.rules.status == 'SUSPENDED'
    assert 'gamepad' in desk.rules.refusal('alfa', False)
    assert 'gamepad' in desk.rules.resume(desk.now, number, '').message
    desk.rules.set_above(desk.now, 'gamepad', False)
    assert desk.rules.refusal('alfa', False) is not None
    assert desk.rules.resume(desk.now, number, 'run 3 repeated').success
    assert desk.kinds() == ['ABOVE', 'CLEARED', 'RESUMED']
    assert desk.rules.refusal('alfa', False) is None
    assert not desk.rules.resume(desk.now, number, '').success


@pytest.mark.req('RES-090')
def test_time_goes_on_while_suspended(desk: Desk) -> None:
    """A suspension does not move the end."""
    desk.hold('alfa', 600.0)
    desk.rules.set_above(desk.now, 'gamepad', True)
    desk.kinds()
    assert desk.go(600.0) == ['WARNED', 'EXPIRED']


@pytest.mark.req('RES-089')
def test_same_news_from_above_is_told_once(desk: Desk) -> None:
    """Only a change is an event."""
    desk.rules.set_above(desk.now, 'gamepad', False)
    desk.rules.set_above(desk.now, 'gamepad', True)
    desk.rules.set_above(desk.now, 'gamepad', True)
    assert desk.kinds() == ['ABOVE']


@pytest.mark.req('RES-089')
def test_taken_with_the_gamepad_armed_starts_suspended(desk: Desk) -> None:
    """The reservation starts, its commands wait."""
    desk.rules.set_above(desk.now, 'gamepad', True)
    number = desk.ask('alfa')
    assert 'gamepad' in desk.rules.take(desk.now, number).message
    assert desk.rules.status == 'SUSPENDED'


# ---- the stop ----------------------------------------------------------------------


@pytest.mark.req('RES-091')
def test_stop_from_above_is_not_released_by_the_holder(desk: Desk) -> None:
    """The holder releases it only after the owner allowed it, with his words."""
    number = desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'SUSPENDED'
    assert desk.rules.stop_release_refusal() is not None
    assert not desk.rules.allow_stop_release(desk.now, number, '').success
    assert desk.rules.allow_stop_release(desk.now, number, 'you may, it was a test').success
    assert desk.rules.stop_release_refusal() is None
    assert desk.rules.resume(desk.now, number, '').success
    assert desk.kinds() == ['ABOVE', 'SUSPENDED', 'STOP_RELEASE_ALLOWED', 'CLEARED', 'RESUMED']


@pytest.mark.req('RES-091')
def test_stop_from_above_released_from_above(desk: Desk) -> None:
    """When who set it releases it the holder can go on."""
    number = desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.set_stop(desk.now, True)
    assert not desk.rules.resume(desk.now, number, '').success
    desk.rules.set_stop(desk.now, False)
    assert desk.rules.resume(desk.now, number, '').success


@pytest.mark.req('RES-043')
def test_stop_of_the_holder_is_its_own(desk: Desk) -> None:
    """A stop asked through the channel of the holder neither suspends nor binds it."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.own_stop(desk.now, 'alfa')
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'ACTIVE'
    assert desk.rules.stop_release_refusal() is None


@pytest.mark.req('RES-043')
def test_own_stop_asked_before_the_stop_is_first_read(desk: Desk) -> None:
    """The first reading of a stop that is not set does not forget the request of the holder."""
    desk.hold('alfa')
    desk.rules.own_stop(desk.now, 'alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.set_stop(desk.now, False)
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'ACTIVE'
    assert desk.rules.stop_release_refusal() is None


@pytest.mark.req('RES-043')
def test_own_stop_does_not_cover_a_later_one(desk: Desk) -> None:
    """The next stop, once the own one is released, comes from above."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.own_stop(desk.now, 'alfa')
    desk.rules.set_stop(desk.now, True)
    desk.rules.set_stop(desk.now, False)
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'SUSPENDED'


@pytest.mark.req('RES-043')
def test_own_stop_that_never_came_is_forgotten(desk: Desk) -> None:
    """A stop long after the own request is not taken for it."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.own_stop(desk.now, 'alfa')
    desk.go(10.0)
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'SUSPENDED'


@pytest.mark.req('RES-043')
def test_own_stop_not_done_covers_nothing(desk: Desk) -> None:
    """If the robot did not do it, a stop that comes is from above."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.own_stop(desk.now, 'alfa')
    desk.rules.no_own_stop(desk.now)
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'SUSPENDED'


@pytest.mark.req('RES-042', 'RES-091')
def test_stop_of_who_waits_is_from_above(desk: Desk) -> None:
    """Everybody may stop the robot; for the holder it is not its own stop."""
    desk.hold('alfa')
    desk.ask('beta')
    desk.rules.set_stop(desk.now, False)
    desk.rules.own_stop(desk.now, 'beta')
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'SUSPENDED'


@pytest.mark.req('RES-043')
def test_stop_found_at_the_start_is_free(desk: Desk) -> None:
    """The robot starts with its stop set: who holds it may release it."""
    desk.rules.set_stop(desk.now, True)
    desk.hold('alfa')
    assert desk.rules.status == 'ACTIVE'
    assert desk.rules.stop_release_refusal() is None


@pytest.mark.req('RES-091')
def test_allow_needs_a_stop_from_above(desk: Desk) -> None:
    """There is nothing to allow without it."""
    number = desk.hold('alfa')
    assert not desk.rules.allow_stop_release(desk.now, number, 'ok').success


# ---- restart -----------------------------------------------------------------------


@pytest.mark.req('RES-060')
def test_restart_keeps_holder_queue_session_and_number(desk: Desk) -> None:
    """After a restart the reservation goes on if its time is not over."""
    desk.rules.set_session(desk.now, True, 'go')
    holder = desk.hold('alfa', 600.0, moves=True)
    waiting = desk.ask('beta')
    text = json.dumps(desk.rules.saved(desk.now))
    desk.rules = Reservations(LIMITS)
    desk.rules.restore(json.loads(text), 100.0)
    assert desk.go(100.0) == ['RESTARTED']
    assert desk.rules.holder.number == holder
    assert desk.rules.status == 'ACTIVE'
    assert desk.rules.session_open
    assert [entry.number for entry in desk.rules.queue] == [waiting]
    assert desk.ask('gamma') == waiting + 1


@pytest.mark.req('RES-060')
def test_restart_after_the_end_of_the_time(desk: Desk) -> None:
    """A time that ended while the node was away ends at once."""
    desk.hold('alfa', 600.0)
    saved = desk.rules.saved(desk.now)
    desk.rules = Reservations(LIMITS)
    desk.now += 700.0
    desk.rules.restore(saved, 700.0)
    assert 'EXPIRED' in desk.go()
    assert desk.rules.status == 'FREE'


@pytest.mark.req('RES-060')
def test_restart_keeps_the_stop_from_above(desk: Desk) -> None:
    """A restart is no way around a stop set from above."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.set_stop(desk.now, True)
    saved = desk.rules.saved(desk.now)
    desk.rules = Reservations(LIMITS)
    desk.rules.restore(saved, 0.0)
    desk.go()
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.stop_release_refusal() is not None
    assert desk.rules.status == 'SUSPENDED'


@pytest.mark.parametrize('clock', [5.0, 90000.0])
@pytest.mark.req('RES-060')
def test_restart_with_another_clock(desk: Desk, clock: float) -> None:
    """The clock starts again with the computer: the time left is the same."""
    desk.hold('alfa', 600.0)
    desk.go(200.0)
    saved = desk.rules.saved(desk.now)
    desk.rules = Reservations(LIMITS)
    desk.now = clock
    desk.rules.restore(saved, 50.0)
    assert desk.go() == ['RESTARTED']
    assert desk.rules.holder.end == clock + 350.0


@pytest.mark.parametrize('older', [False, True])
@pytest.mark.req('RES-060', 'RES-101')
def test_the_silence_begins_again_at_a_restart(desk: Desk, older: bool) -> None:
    """What the holder did before is not all saved, and not at all by an older version."""
    limits = Limits(offer=10.0, warning=60.0, maximum=3600.0, idle=300.0)
    desk.hold('alfa', 3000.0)
    desk.ask('beta')
    saved = desk.rules.saved(desk.now)
    if older:
        for entry in (saved['holder'], *saved['queue']):
            del entry['acted'], entry['idle_told']
    desk.now += 400.0  # alfa drives: its commands are not saved
    desk.rules = Reservations(limits)
    desk.rules.restore(saved, 2.0)
    assert desk.go() == ['RESTARTED']
    assert desk.go(299.0) == []
    assert desk.go(1.0) == ['WARNED']
    assert 'nothing from you for 300 s' in desk.events[-1].text


@pytest.mark.req('RES-060')
def test_stop_set_during_a_restart_is_from_above(desk: Desk) -> None:
    """The holder may not release a stop set while the service was away."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    saved = desk.rules.saved(desk.now)
    desk.rules = Reservations(LIMITS)
    desk.rules.restore(saved, 1.0)
    desk.go()
    desk.rules.set_stop(desk.now, True)
    assert desk.rules.status == 'SUSPENDED'
    assert desk.rules.stop_release_refusal() is not None


@pytest.mark.req('RES-086')
def test_answer_names_who_asked(desk: Desk) -> None:
    """The answer goes to who asked the release, once."""
    holder = desk.hold('alfa')
    desk.rules.ask_release(desk.now, desk.ask('beta'), 'please')
    desk.rules.ask_release(desk.now, desk.ask('gamma'), 'please')
    desk.rules.answer(desk.now, holder, 'soon')
    desk.rules.answer(desk.now, holder, 'now')
    desk.kinds()
    texts = [event.text for event in desk.events if event.kind == 'ANSWERED']
    assert texts == ['to beta, gamma: soon', 'now']


@pytest.mark.req('RES-060')
def test_restart_with_an_offer_offers_again(desk: Desk) -> None:
    """An offer in course gets its whole time again."""
    number = desk.ask('alfa')
    saved = desk.rules.saved(desk.now)
    desk.rules = Reservations(LIMITS)
    desk.now += 9.0
    desk.rules.restore(saved, 9.0)
    desk.go()
    desk.go(5.0)
    assert desk.rules.take(desk.now, number).success


# ---- recording ---------------------------------------------------------------------


@pytest.mark.req('RES-052')
def test_recording_wanted_for_the_session_or_the_holder(desk: Desk) -> None:
    """One file for a session, or for a reservation with no session."""
    assert not desk.rules.recording_wanted
    desk.rules.request(desk.now, 'mover', 'x', 60.0, True)
    assert not desk.rules.recording_wanted
    number = desk.ask('alfa')
    assert desk.rules.recording_wanted
    desk.rules.set_session(desk.now, True, 'go')
    desk.rules.release(desk.now, number, '')
    desk.go()
    assert desk.rules.recording_wanted
    desk.rules.set_session(desk.now, False, 'enough')
    assert not desk.rules.recording_wanted


@pytest.mark.req('RES-099')
def test_a_recording_that_is_asked_needs_no_reservation(desk: Desk) -> None:
    """It starts and ends on request, whoever has the robot, and nobody is made to wait."""
    rules = desk.rules
    assert rules.set_recording(desk.now, True).success
    assert rules.recording_wanted and rules.holder is None
    number = desk.hold('alfa')
    assert rules.release(desk.now, number, 'done').success
    desk.go()
    assert rules.recording_wanted
    assert rules.set_recording(desk.now, False).success
    assert not rules.recording_wanted
    assert not rules.set_recording(desk.now, False).success


@pytest.mark.req('RES-050', 'RES-099')
def test_a_recording_that_is_asked_is_in_the_timeline(desk: Desk) -> None:
    """The start and the end that were asked are events; a refusal is not."""
    desk.rules.set_recording(desk.now, True)
    desk.rules.set_recording(desk.now, True)
    desk.rules.set_recording(desk.now, False)
    assert desk.kinds() == ['RECORDING_ASKED', 'RECORDING_END_ASKED']


@pytest.mark.req('RES-099')
def test_what_is_recorded_already_is_not_asked_again(desk: Desk) -> None:
    """A second request, and one in a session, are refused; the file is one."""
    assert desk.rules.set_recording(desk.now, True).success
    assert not desk.rules.set_recording(desk.now, True).success
    desk.rules.set_recording(desk.now, False)
    desk.rules.set_session(desk.now, True, 'go')
    assert not desk.rules.set_recording(desk.now, True).success
    desk.rules.set_session(desk.now, False, 'enough')
    assert not desk.rules.recording_wanted


@pytest.mark.req('RES-099')
def test_a_session_in_a_recording_does_not_end_it(desk: Desk) -> None:
    """The one who asked it ends it, not the session that came and went."""
    desk.rules.set_recording(desk.now, True)
    desk.rules.set_session(desk.now, True, 'go')
    desk.rules.set_session(desk.now, False, 'enough')
    assert desk.rules.recording_wanted


@pytest.mark.req('RES-060')
def test_a_recording_that_was_asked_goes_on_after_a_restart(desk: Desk) -> None:
    """The request is in what is saved; a file of an older version has none."""
    desk.rules.set_recording(desk.now, True)
    saved = desk.rules.saved(desk.now)
    after = Desk.__new__(Desk)
    after.now, after.events, after.rules = desk.now, [], Reservations(LIMITS)
    after.rules.restore(json.loads(json.dumps(saved)), 1.0)
    after.go()
    assert after.rules.recording_wanted
    del saved['recording_asked']
    after.rules = Reservations(LIMITS)
    after.rules.restore(saved, 1.0)
    after.go()
    assert after.rules.ready and not after.rules.recording_wanted


@pytest.mark.req('RES-120')
def test_who_waits_for_the_session_is_told_how_it_is_opened(desk: Desk) -> None:
    """Only who moves the robot waits for it, and only its answer says so."""
    ask = desk.rules.request
    assert 'reservation session open' in ask(desk.now, 'alfa', 'test', 60.0, True).message
    assert 'session' not in ask(desk.now, 'beta', 'test', 60.0, False).message


@pytest.mark.req('RES-117')
def test_after_a_restart_a_recording_can_be_asked_anew(desk: Desk) -> None:
    """Until it is known whether the one of before goes on, a request is a new one."""
    desk.rules.set_recording(desk.now, True)
    saved = desk.rules.saved(desk.now)
    after = Desk.__new__(Desk)
    after.now, after.events, after.rules = desk.now, [], Reservations(LIMITS)
    after.rules.restore(saved, 1.0)
    after.go()
    assert after.rules.recording_of_before
    assert after.rules.set_recording(after.now, True).success
    assert after.rules.recording_wanted and not after.rules.recording_of_before
    assert not after.rules.set_recording(after.now, True).success


@pytest.mark.req('RES-100')
def test_reservations_can_be_left_out_of_the_recordings(desk: Desk) -> None:
    """Then only a session and a request are recorded."""
    desk.rules.record_reservations = False
    desk.hold('alfa')
    desk.ask('beta')
    assert not desk.rules.recording_wanted
    desk.rules.set_session(desk.now, True, 'go')
    assert desk.rules.recording_wanted


@pytest.mark.req('RES-115')
def test_sessions_can_be_left_out_of_the_recordings(desk: Desk) -> None:
    """Then a session starts no file, and the one that is asked inside ends alone."""
    rules = desk.rules
    rules.record_sessions = rules.record_reservations = False
    rules.set_session(desk.now, True, 'go')
    desk.hold('alfa', moves=True)
    assert not rules.recording_wanted
    assert rules.set_recording(desk.now, True).success
    assert rules.recording_wanted
    assert rules.set_recording(desk.now, False).success
    assert not rules.recording_wanted
    assert rules.session_open and rules.holder.who == 'alfa'


@pytest.mark.req('RES-115')
def test_reservations_alone_can_be_recorded(desk: Desk) -> None:
    """Each parameter tells of its own: a session with nobody in it has no file."""
    desk.rules.record_sessions = False
    desk.rules.set_session(desk.now, True, 'go')
    assert not desk.rules.recording_wanted
    number = desk.hold('alfa', moves=True)
    assert desk.rules.recording_wanted
    desk.rules.release(desk.now, number, 'done')
    desk.go()
    assert not desk.rules.recording_wanted


# ---- errors inside -----------------------------------------------------------------


@pytest.mark.req('RES-062')
def test_error_inside_leaves_nobody_with_the_robot(desk: Desk) -> None:
    """After an error nothing passes, the session is closed, and the timeline tells it."""
    desk.rules.set_session(desk.now, True, 'go')
    desk.hold('alfa', moves=True)
    desk.ask('beta')
    desk.kinds()
    desk.rules.holder.end = None  # what no code should do
    desk.go()
    assert not desk.rules.ready
    assert desk.rules.refusal('alfa', True) is not None
    assert not desk.rules.session_open
    assert desk.go(1.0) == ['RESTARTED']
    assert desk.rules.status == 'FREE'
    assert desk.rules.queue == []
    assert desk.ask('gamma')


@pytest.mark.req('RES-060')
def test_file_that_cannot_be_used_starts_with_nobody(desk: Desk) -> None:
    """A state that does not go with its holder is not believed."""
    desk.hold('alfa')
    saved = {**desk.rules.saved(desk.now), 'holder': None}
    desk.rules = Reservations(LIMITS)
    desk.rules.restore(saved, 0.0)
    desk.go()
    assert desk.go(1.0) == ['RESTARTED']
    assert desk.rules.status == 'FREE'


@pytest.mark.req('RES-062')
def test_not_ready_refuses() -> None:
    """Before the first calls of the ticker nothing is accepted."""
    rules = Reservations(LIMITS)
    assert not rules.request(0.0, 'alfa', 'x', 60.0, False).success
    assert not rules.set_session(0.0, True, 'go').success


@pytest.mark.req('RES-041')
def test_resume_waits_again_when_somebody_acts_again(desk: Desk) -> None:
    """The gamepad taken again before the resume suspends again."""
    number = desk.hold('alfa')
    for acting in (True, False, True):
        desk.rules.set_above(desk.now, 'gamepad', acting)
    assert 'gamepad' in desk.rules.resume(desk.now, number, '').message
    desk.rules.set_above(desk.now, 'gamepad', False)
    assert desk.rules.resume(desk.now, number, '').success


@pytest.mark.req('RES-043')
def test_failure_of_earlier_work_does_not_touch_the_own_stop(desk: Desk) -> None:
    """What was asked before the stop, and fails because of it, says nothing about it."""
    desk.hold('alfa')
    desk.rules.set_stop(desk.now, False)
    desk.rules.own_stop(desk.now, 'alfa')
    desk.rules.own_stop(desk.now + 1.0, 'alfa')
    desk.rules.no_own_stop(desk.now)
    desk.rules.set_stop(desk.now, True)
    assert not desk.rules.above


@pytest.mark.req('RES-084')
def test_start_not_known_with_the_session_closed(desk: Desk) -> None:
    """Who moves waits for the owner, and the others do not wait for it."""
    desk.hold('alfa', 60.0)
    moving = desk.rules.request(desk.now, 'beta', 'x', 300.0, True)
    still = desk.rules.request(desk.now, 'gamma', 'x', 60.0, False)
    assert moving.expected_start == 0.0
    assert still.expected_start == pytest.approx(desk.now + 60.0)


@pytest.mark.req('RES-062')
def test_after_an_error_nobody_is_answered(desk: Desk) -> None:
    """Who asked the release before the error is not named after it."""
    desk.hold('alfa')
    second = desk.rules.request(desk.now, 'beta', 'x', 60.0, False)
    desk.rules.ask_release(desk.now, second.number, 'please')
    desk.rules.fail('test')
    for _ in range(200):
        desk.now += 0.1
        desk.rules.loop_manager(desk.now)
    first = desk.rules.request(desk.now, 'gamma', 'x', 60.0, False)
    desk.rules.take(desk.now, first.number)
    desk.rules.take_events()
    assert desk.rules.answer(desk.now, first.number, 'words').success
    assert desk.rules.take_events()[-1].text == 'words'
