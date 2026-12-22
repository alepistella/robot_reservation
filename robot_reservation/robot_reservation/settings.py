# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
What the parameters of the node say about the robot, with no ROS inside.

A command is one line, `<type> <name> [flags]`; a watch is one line,
`<label> <type> <topic> <field> <value> <effect> [latched]`. The README has the
meaning of every word.
"""

from dataclasses import dataclass
from dataclasses import field
import re
from typing import Callable

COMMAND_FLAGS = ('moves', 'stop', 'stop_release', 'may_stop')
EFFECTS = ('suspend', 'busy', 'stop')
NAME = re.compile(r'(?!.*__)[A-Za-z_]\w*(/[A-Za-z_]\w*)*', re.ASCII)  # a relative ROS name


@dataclass(frozen=True)
class Command:
    """A topic or a service of the robot that only the holder may use."""

    kind: str
    name: str
    flags: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Watch:
    """A field of a topic that tells that something above the reservation acts."""

    label: str
    kind: str
    topic: str
    field: str
    value: str
    effect: str
    latched: bool


@dataclass(frozen=True)
class Robot:
    """The commands of one robot, what tells who acts on it, and the times to wait."""

    topics: list[Command]
    services: list[Command]
    watches: list[Watch]
    service_timeout: float  # s, longest wait for a service of the robot
    writer_timeout: float  # s, a command of others older than this has ended
    clock: Callable[[], float]  # seconds, on a clock that never goes back


def commands(lines: list[str]) -> list[Command]:
    """Read the lines of the commands; raise ValueError for one that is wrong."""
    found = []
    for line in lines:
        words = line.split()
        if not words:
            continue
        if len(words) < 2 or words[0].count('/') != 2:
            raise ValueError('command %r: it takes a type and a name' % line)
        if not NAME.fullmatch(words[1]):
            raise ValueError('command %r: the name has no slash before it' % line)
        unknown = set(words[2:]) - set(COMMAND_FLAGS)
        if unknown:
            raise ValueError('command %r: unknown %s' % (line, ', '.join(sorted(unknown))))
        found.append(Command(words[0], words[1], frozenset(words[2:])))
    names = [command.name for command in found]
    if len(set(names)) != len(names):
        raise ValueError('a command is written twice')
    return found


def watches(lines: list[str]) -> list[Watch]:
    """Read the lines of the watches; raise ValueError for one that is wrong."""
    found = []
    for line in lines:
        words = line.split()
        if not words:
            continue
        latched = words[-1] == 'latched'
        if latched:
            words.pop()
        if len(words) != 6 or words[1].count('/') != 2:
            raise ValueError('watch %r: label, type, topic, field, value and effect' % line)
        if not NAME.fullmatch(words[2].removeprefix('/')):
            raise ValueError('watch %r: the name of the topic is wrong' % line)
        if words[5] not in EFFECTS:
            raise ValueError('watch %r: the effect is one of %s' % (line, ', '.join(EFFECTS)))
        label, kind, topic, name, value, effect = words
        found.append(Watch(label, kind, topic, name, value, effect, latched))
    if len({watch.label for watch in found}) != len(found):
        raise ValueError('a label of a watch is written twice')
    return found


def holds(message: object, watch: Watch) -> bool:
    """Return whether the field of the message has the value of the watch."""
    value = message
    for name in watch.field.split('.'):
        value = getattr(value, name)
    return str(value).lower() == watch.value.lower()
