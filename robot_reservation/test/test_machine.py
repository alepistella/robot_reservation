# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Unit tests of the base of the state machines, and of the rules that all of them follow."""

from pathlib import Path
import re

import pytest

from robot_reservation import states
from robot_reservation.machine import ErrorPolicy
from robot_reservation.machine import StateMachine

PACKAGE = Path(__file__).parents[1]
SOURCES = PACKAGE / 'robot_reservation'
WORK = 30
TABLES = {
    'Reservations': (states.RESERVATION_NAMES, states.RESERVATION_TRANSITIONS),
    'Recorder': (states.RECORDER_NAMES, states.RECORDER_TRANSITIONS),
    'Channels': (states.CHANNELS_NAMES, states.CHANNELS_TRANSITIONS),
}


class Machine(StateMachine):
    """A machine that writes what it does and breaks when it is told."""

    NAMES = {**states.COMMON_NAMES, WORK: 'WORK'}
    TRANSITIONS = {states.SETUP: (states.IDLE,), states.IDLE: (WORK,)}

    def __init__(self) -> None:
        """Make the machine."""
        super().__init__('machine', ErrorPolicy(2, 1.0, 5.0), self._write)
        self.done: list = []
        self.errors: list[str] = []
        self.broken = False
        self.free_broken = False

    def _write(self, text: str, error: bool) -> None:
        """Keep the lines that tell an error."""
        if error:
            self.errors.append(text)

    def on_exit_state(self, state: int) -> None:
        """Write the exit."""
        self.done.append(('exit', state, self.state))

    def on_enter_state(self, state: int) -> None:
        """Write the entry."""
        self.done.append(('enter', state, self.state))

    def free(self) -> None:
        """Write it; break when told."""
        self.done.append('free')
        if self.free_broken:
            raise OSError('stuck')

    def state_setup(self, now: float) -> None:
        """Break when told."""
        if self.broken:
            raise RuntimeError('broken')
        self.change_machine_state(states.IDLE)

    def state_idle(self, now: float) -> None:
        """Work."""
        self.operational()


def run(machine: StateMachine, start: float, end: float, step: float = 0.1) -> None:
    """Tick a machine from one time to another."""
    for count in range(round((end - start) / step) + 1):
        machine.loop_manager(start + count * step)


@pytest.mark.req('RES-061')
def test_init_setup_idle_one_state_for_each_call() -> None:
    """Every call runs one state; the time of entry is that of the call."""
    machine = Machine()
    seen = []
    for now in (1.0, 2.0, 3.0):
        machine.loop_manager(now)
        seen.append((machine.state, machine.entered_state_in, machine.ready))
    assert seen == [(states.SETUP, 1.0, False), (states.IDLE, 2.0, True), (states.IDLE, 2.0, True)]


@pytest.mark.req('RES-061')
def test_exit_then_state_then_enter() -> None:
    """The two actions are done around the change, and only when they are asked."""
    machine = Machine()
    run(machine, 0.0, 0.2)
    machine.done.clear()
    machine.change_machine_state(WORK)
    assert machine.done == [('exit', states.IDLE, states.IDLE), ('enter', WORK, WORK)]


@pytest.mark.req('RES-061')
def test_transition_not_declared_is_an_error() -> None:
    """A change that is not in the table is not made."""
    machine = Machine()
    run(machine, 0.0, 0.2)
    machine.change_machine_state(states.SETUP)
    assert machine.state == states.ERROR
    assert 'not declared' in machine.last_error


@pytest.mark.req('RES-061')
def test_error_retry_failure_restart() -> None:
    """Two retries, a second apart, then FAILURE for five seconds, then again."""
    machine = Machine()
    machine.broken = machine.free_broken = True
    machine.done.clear()
    visited = []
    for count in range(120):
        machine.loop_manager(count * 0.1)
        if not visited or visited[-1] != machine.state:
            visited.append(machine.state)
    again = [states.ERROR, states.INIT, states.SETUP]
    assert visited[:3] == [states.ERROR, states.INIT, states.ERROR]
    assert states.FAILURE in visited
    assert set(visited) <= {*again, states.FAILURE}
    machine.broken = machine.free_broken = False
    run(machine, 12.0, 24.0)
    assert machine.state == states.IDLE
    assert machine.error_count == 0


@pytest.mark.parametrize('name', TABLES)
@pytest.mark.req('RES-061')
def test_tables_are_whole(name: str) -> None:
    """Every state has a name, a way in and a way out."""
    names, table = TABLES[name]
    own = set(names) - {states.INIT, states.ERROR, states.FAILURE}
    assert set(table) == own
    reached = {state for targets in table.values() for state in targets}
    assert own - {states.SETUP} <= reached
    assert reached <= own


@pytest.mark.req('RES-061')
def test_state_is_changed_in_one_place() -> None:
    """No file assigns the state of a machine but its base class, once and at the start."""
    found = [
        (path.name, line.strip())
        for path in sorted(SOURCES.glob('*.py'))
        for line in path.read_text().splitlines()
        if re.search(r'\.state = ', line)
    ]
    assert [name for name, _ in found if name != 'demo_agent.py'] == ['machine.py', 'machine.py']


@pytest.mark.parametrize('name', TABLES)
@pytest.mark.req('RES-096')
def test_tables_of_the_design_are_those_of_the_code(name: str) -> None:
    """DESIGN.md has a line for every state, with where it may go."""
    names, table = TABLES[name]
    text = (PACKAGE / 'DESIGN.md').read_text().split('### `%s`' % name)[1].split('\n### ')[0]
    lines = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if cells[0].isdigit():
            lines[int(cells[0])] = (cells[1], cells[3])
    assert set(lines) == set(table)
    for state, (label, to) in lines.items():
        assert label == names[state]
        assert sorted(re.findall(r'[A-Z_]{2,}', to)) == sorted(names[s] for s in table[state])
