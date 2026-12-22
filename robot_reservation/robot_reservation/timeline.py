# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Print the timeline of a session from its recording: who, what, when.

    ros2 run robot_reservation timeline <recording> [<recording> ...]

The events of the reservation and the commands that each agent sent on its
channel are topics of the recording: nothing else is needed. The recordings of
several robots make one timeline, with the name of the robot in each line.
"""

import argparse
from collections.abc import Iterable
import datetime
import sys

EVENT = 'robot_reservation_interfaces/msg/ReservationEvent'
STATE = 'robot_reservation_interfaces/msg/ReservationState'
GAP_S = 1.0  # a silence longer than this ends a run of commands
SAME_S = 0.1  # equal lines of two recordings nearer than this are the same fact
ENDS = ('closed ', 'INTERRUPTED ')  # words of RECORDER at the end of a file

Line = tuple[float, str, str, str, str]  # time, kind, who, text, robot


def runs(times: Iterable[float], gap: float = GAP_S) -> list[tuple[float, float, int]]:
    """Gather the times of the commands in runs: start, end, how many."""
    found: list[tuple[float, float, int]] = []
    for time in times:
        if found and time - found[-1][1] <= gap:
            found[-1] = (found[-1][0], time, found[-1][2] + 1)
        else:
            found.append((time, time, 1))
    return found


def robot_of(root: str) -> str:
    """Return the robot of a topic, or of a namespace, of the reservation."""
    return root.partition('/reservation')[0].strip('/')


def channel(topic: str, roots: Iterable[str]) -> tuple[str, str] | None:
    """Return the agent and the command of a topic of a channel, None for another topic."""
    for root in roots:
        if topic.startswith(root + '/'):
            who, _, command = topic.removeprefix(root + '/').partition('/')
            if command:
                return who, command
    return None


def commands(sent: dict[str, list[float]], roots: Iterable[str]) -> list[Line]:
    """Return one line for each run of commands that an agent sent."""
    lines = []
    for topic, times in sent.items():
        found = channel(topic, roots)
        if found is not None:
            for start, end, count in runs(times):
                text = '%s: %d messages in %.1f s' % (found[1], count, end - start)
                lines.append((start, 'SENT', found[0], text, robot_of(topic)))
    return lines


def text_of(line: Line, robots: bool = False) -> str:
    """Return a line of the timeline as it is printed, with the robot if they are many."""
    clock = datetime.datetime.fromtimestamp(line[0]).strftime('%H:%M:%S.%f')[:-3]
    robot = '%-10s ' % line[4] if robots else ''
    return '%s  %s%-14s %-10s %s' % (clock, robot, line[1], line[2] or '-', line[3])


def of_this_file(events: list[Line], start: float) -> list[Line]:
    """
    Drop what is in the recording before: a new file gets the timeline from its beginning.

    The facts between the end of that recording and the start of this one stay.
    """
    first: dict[str, int] = {}
    for place, (when, kind, _, text, robot) in enumerate(events):
        if when < start and kind == 'RECORDER' and text.startswith(ENDS):
            first[robot] = place + 1
    return [line for place, line in enumerate(events) if place >= first.get(line[4], 0)]


def joined(recordings: Iterable[list[Line]]) -> list[Line]:
    """Make one timeline of several; what two recordings both have is written once."""
    found: list[Line] = []
    for lines in recordings:
        others: dict[tuple[str, ...], list[float]] = {}
        for line in found:
            others.setdefault(line[1:], []).append(line[0])
        for line in lines:
            times = others.get(line[1:], [])
            twin = next((time for time in times if abs(time - line[0]) < SAME_S), None)
            if twin is None:
                found.append(line)
            else:
                times.remove(twin)
    return sorted(found, key=lambda line: line[0])


def read(path: str) -> list[Line]:
    """Read a recording and return its timeline."""
    from rclpy.serialization import deserialize_message  # here: the rest needs no ROS
    from robot_reservation_interfaces.msg import ReservationEvent
    import rosbag2_py

    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=path, storage_id=''), rosbag2_py.ConverterOptions('', '')
    )
    types = {topic.name: topic.type for topic in reader.get_all_topics_and_types()}
    roots = [name.rpartition('/')[0] for name, kind in types.items() if kind == STATE]
    wanted = [name for name in types if types[name] == EVENT or channel(name, roots)]
    if not wanted:
        return []
    reader.set_filter(rosbag2_py.StorageFilter(topics=wanted))
    lines: list[Line] = []
    sent: dict[str, list[float]] = {}
    last: dict[str, float] = {}
    start = 0.0
    while reader.has_next():
        topic, data, received = reader.read_next()
        start = start or received * 1.0e-9
        if types[topic] == EVENT:
            event = deserialize_message(data, ReservationEvent)
            when = event.stamp.sec + event.stamp.nanosec * 1.0e-9
            before = last.get(topic, 0.0)
            if before <= when + 0.001:  # facts of the same moment stay in their order
                when = max(before, when)
            last[topic] = when
            lines.append((when, event.kind, event.who, event.text, robot_of(topic)))
        else:
            sent.setdefault(topic, []).append(received * 1.0e-9)
    return sorted(of_this_file(lines, start) + commands(sent, roots), key=lambda line: line[0])


def main(arguments: list[str] | None = None) -> int:
    """Print the timeline; the exit status is 1 when the recording has none."""
    parser = argparse.ArgumentParser(prog='timeline', description='Timeline of a recording.')
    parser.add_argument('recording', nargs='+', help='directory written by ros2 bag record')
    parser.add_argument('--who', help='only the lines of this agent')
    words = parser.parse_args(arguments)
    lines = joined(read(path) for path in words.recording)
    lines = [line for line in lines if words.who in (None, line[2])]
    if not lines:
        print('no reservation in this recording', file=sys.stderr)
        return 1
    robots = len({line[4] for line in lines}) > 1
    print('\n'.join(text_of(line, robots) for line in lines))
    return 0


if __name__ == '__main__':
    sys.exit(main())
