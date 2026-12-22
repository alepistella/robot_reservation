# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Base class of the state machines of the package, with no ROS inside.

A ticker calls `loop_manager(now)`: it runs the handler of the current state once
and returns. No handler waits. The state changes in one function only,
`change_machine_state`, which refuses a transition that is not declared in
`states.py`. An error is counted and the machine starts again from INIT; beyond
its retries it stays in FAILURE for its restart time.
"""

from dataclasses import dataclass
from typing import Callable

from robot_reservation import states

Say = Callable[[str, bool], None]  # the words, and whether it is an error


@dataclass(frozen=True)
class ErrorPolicy:
    """How a machine recovers from an error."""

    max_retries: int = 3
    retry_interval: float = 1.0  # s in ERROR before INIT
    failure_restart: float = 5.0  # s in FAILURE before INIT


class StateMachine:
    """A machine with INIT, SETUP, IDLE, ERROR and FAILURE; the others are of the subclass."""

    NAMES: dict[int, str] = states.COMMON_NAMES
    TRANSITIONS: dict[int, tuple[int, ...]] = {}

    def __init__(self, name: str, policy: ErrorPolicy, say: Say | None = None) -> None:
        """Make the state machine."""
        self.name = name
        self.policy = policy
        self.state = states.INIT
        self.entered_state_in = 0.0  # time at which the current state was entered
        self.error_count = 0
        self.last_error = ''
        self._say = say
        self._now = 0.0
        self.handlers: dict[int, Callable[[float], None]] = {
            states.INIT: self.state_init,
            states.SETUP: self.state_setup,
            states.IDLE: self.state_idle,
            states.ERROR: self._state_error,
            states.FAILURE: self._state_failure,
        }

    @property
    def ready(self) -> bool:
        """Return whether the machine has done its SETUP and works."""
        return states.IDLE <= self.state < states.FAILURE

    def in_state_for(self, now: float) -> float:
        """Return the seconds spent in the current state."""
        return now - self.entered_state_in

    def say(self, text: str, error: bool = False) -> None:
        """Write a line of the log with the machine and its state."""
        if self._say is not None:
            self._say('%s\t%s\t%s' % (self.name, self.NAMES[self.state], text), error)

    def loop_manager(self, now: float) -> None:
        """Run the current state once. Called by the ticker."""
        self._now = now
        try:
            self.handlers[self.state](now)
        except Exception as error:  # noqa: B902 a handler must never stop the ticker
            self.fail('%s: %r' % (self.NAMES[self.state], error))

    def transition_allowed(self, old: int, new: int) -> bool:
        """Return whether the machine may go from one state to another."""
        if new == states.ERROR:
            return True
        if old == states.INIT:
            return new == states.SETUP
        if old == states.ERROR:
            return new in (states.INIT, states.FAILURE)
        if old == states.FAILURE:
            return new == states.INIT
        return new in self.TRANSITIONS.get(old, ())

    def change_machine_state(self, state: int, do_actions: bool = True, reason: str = '') -> None:
        """
        Change the state: exit actions, new state, enter actions. No other code does it.

        A transition that is not declared is a defect of the code: it is not made,
        and the machine goes to ERROR.
        """
        old = self.state
        if not self.transition_allowed(old, state):
            self.fail('transition %s -> %s not declared' % (self.NAMES[old], self.NAMES[state]))
            return
        if do_actions:
            self.on_exit_state(old)
        self.state = state
        self.entered_state_in = self._now
        self.say('from %s%s' % (self.NAMES[old], ': ' + reason if reason else ''))
        if do_actions:
            self.on_enter_state(state)

    def fail(self, reason: str) -> None:
        """Count an error, free the resources and go to ERROR."""
        self.last_error = reason
        self.error_count += 1
        self.say(reason, error=True)
        self.change_machine_state(states.ERROR, False, reason)
        try:
            self.free()
        except Exception as error:  # noqa: B902 the recovery goes on
            self.say('free failed: %r' % error, error=True)

    def operational(self) -> None:
        """Forget the errors: the machine has reached its work after a whole SETUP."""
        self.error_count = 0

    # ---- what a subclass may write -------------------------------------------------
    def on_exit_state(self, state: int) -> None:
        """Do the actions on leaving a state; return at once."""

    def on_enter_state(self, state: int) -> None:
        """Do the actions on entering a state; return at once."""

    def free(self) -> None:
        """Free the resources; return at once."""

    def state_init(self, now: float) -> None:
        """Leave everything clean, then go to SETUP."""
        self.free()
        self.change_machine_state(states.SETUP)

    def state_setup(self, now: float) -> None:
        """Take the resources, then go to work."""
        raise NotImplementedError

    def state_idle(self, now: float) -> None:
        """Be ready."""
        raise NotImplementedError

    # ---- recovery ------------------------------------------------------------------
    def _state_error(self, now: float) -> None:
        """Wait, then try again from INIT; beyond the retries go to FAILURE."""
        if self.error_count > self.policy.max_retries:
            self.change_machine_state(states.FAILURE, True, self.last_error)
        elif self.in_state_for(now) >= self.policy.retry_interval:
            self.change_machine_state(states.INIT, True, 'retry %d' % self.error_count)

    def _state_failure(self, now: float) -> None:
        """Stay still for the restart time, then start with a fresh count."""
        if self.in_state_for(now) >= self.policy.failure_restart:
            self.error_count = 0
            self.change_machine_state(states.INIT, True, 'restart')
