# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Unit tests of the lines of the parameters and of the file of the restart."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot_reservation.settings import commands
from robot_reservation.settings import holds
from robot_reservation.settings import watches
from robot_reservation.store import load
from robot_reservation.store import save


@pytest.mark.req('RES-080')
def test_commands() -> None:
    """Type, name and flags; an empty line is no command."""
    found = commands(['', 'std_srvs/srv/Trigger emergency/release stop_release', 'a/msg/B c'])
    assert [command.name for command in found] == ['emergency/release', 'c']
    assert found[0].flags == {'stop_release'}
    assert found[1].kind == 'a/msg/B'


@pytest.mark.parametrize(
    'line',
    ['a/msg/B', 'Twist cmd_vel', 'a/msg/B c jumps', 'a/msg/B /c', 'a/msg/B c//d', 'a/msg/B 1c'],
)
@pytest.mark.req('RES-097')
def test_wrong_command(line: str) -> None:
    """A wrong line stops the start: it is not left out in silence."""
    with pytest.raises(ValueError):
        commands([line])


@pytest.mark.req('RES-097')
def test_command_written_twice() -> None:
    """The same name twice is an error."""
    with pytest.raises(ValueError):
        commands(['a/msg/B c', 'a/msg/D c'])


@pytest.mark.req('RES-080')
def test_watches() -> None:
    """All the words, with the last one optional."""
    found = watches(['', 'pad a/msg/B t armed true suspend latched', 'cal a/msg/C u s 1 busy'])
    assert [watch.latched for watch in found] == [True, False]
    assert (found[1].field, found[1].value, found[1].effect) == ('s', '1', 'busy')


@pytest.mark.parametrize(
    'line',
    [
        'pad a/msg/B t armed true',
        'pad B t armed true suspend',
        'pad a/msg/B t f 1 jump',
        'pad a/msg/B t! f 1 busy',
    ],
)
@pytest.mark.req('RES-097')
def test_wrong_watch(line: str) -> None:
    """A wrong line stops the start."""
    with pytest.raises(ValueError):
        watches([line])


@pytest.mark.req('RES-097')
def test_watch_label_written_twice() -> None:
    """Two watches with one label would hide each other."""
    with pytest.raises(ValueError):
        watches(['x a/msg/B t f 1 busy', 'x a/msg/B t g 1 busy'])


@pytest.mark.req('RES-080')
def test_holds() -> None:
    """Truth, number and a field inside a field."""
    message = SimpleNamespace(armed=True, state=SimpleNamespace(code=1))
    assert holds(message, watches(['x a/msg/B t armed true busy'])[0])
    assert holds(message, watches(['x a/msg/B t state.code 1 busy'])[0])
    assert not holds(message, watches(['x a/msg/B t state.code 2 busy'])[0])


@pytest.mark.req('RES-060')
def test_store(tmp_path: Path) -> None:
    """What is saved is read; no file is no memory; a wrong one is an error."""
    path = tmp_path / 'new' / 'reservations.json'
    assert load(path) is None
    save(path, {'last_id': 3})
    save(path, {'last_id': 4})
    assert load(path) == {'last_id': 4}
    assert [file.name for file in path.parent.iterdir()] == ['reservations.json']
    path.write_text(json.dumps([1]))
    with pytest.raises(ValueError):
        load(path)
