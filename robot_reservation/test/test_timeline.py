# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Unit tests of the timeline, with the reading of the recording made by the test."""

from pathlib import Path

import pytest

from robot_reservation import timeline

ROOTS = ['/r/reservation']


@pytest.mark.req('RES-054')
def test_runs() -> None:
    """A silence ends a run; the limit itself does not."""
    assert timeline.runs([1.0, 1.5, 2.5, 4.0]) == [(1.0, 2.5, 3), (4.0, 4.0, 1)]
    assert timeline.runs([]) == []


@pytest.mark.parametrize(
    ('topic', 'found'),
    [
        ('/r/reservation/alfa/cmd_vel', ('alfa', 'cmd_vel')),
        ('/r/reservation/alfa/arm/speed', ('alfa', 'arm/speed')),
        ('/r/reservation/state', None),
        ('/r/cmd_vel', None),
    ],
)
@pytest.mark.req('RES-054')
def test_channel(topic: str, found: tuple[str, str] | None) -> None:
    """Only a topic of a channel has an owner."""
    assert timeline.channel(topic, ROOTS) == found


@pytest.mark.req('RES-054')
def test_commands_say_who_and_how_many() -> None:
    """One line for each run, with the name of the agent."""
    sent = {'/r/reservation/alfa/cmd_vel': [1.0, 1.1, 5.0], '/r/reservation/state': [1.0]}
    lines = timeline.commands(sent, ROOTS)
    assert lines[0] == (1.0, 'SENT', 'alfa', 'cmd_vel: 2 messages in 0.1 s', 'r')
    assert len(lines) == 2


@pytest.mark.req('RES-054')
def test_main_prints_one_agent(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lines can be those of one agent only; none is an error."""
    lines = [(1.0, 'TAKEN', 'alfa', 'for 60 s', 'r'), (2.0, 'ASKED', 'beta', 'x', 'r')]
    monkeypatch.setattr(timeline, 'read', lambda path: lines)
    assert timeline.main(['bag', '--who', 'alfa']) == 0
    told = capsys.readouterr().out
    assert 'TAKEN' in told
    assert 'beta' not in told
    assert timeline.main(['bag', '--who', 'gamma']) == 1


@pytest.mark.req('RES-054')
def test_several_robots_make_one_timeline(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recordings of the robots are one timeline, and each line names its robot."""
    bags = {
        'one': [(1.0, 'TAKEN', 'alfa', 'for 60 s', 'r1'), (3.0, 'RELEASED', 'alfa', 'ok', 'r1')],
        'two': [(2.0, 'TAKEN', 'beta', 'for 60 s', 'r2')],
    }
    monkeypatch.setattr(timeline, 'read', bags.__getitem__)
    assert timeline.main(['one', 'two']) == 0
    told = [line.split()[1:3] for line in capsys.readouterr().out.splitlines()]
    assert told == [['r1', 'TAKEN'], ['r2', 'TAKEN'], ['r1', 'RELEASED']]


@pytest.mark.req('RES-095')
def test_the_recording_before_is_left_out() -> None:
    """A new file gets the whole timeline: its own part starts after the end of the last file."""
    events = [
        (1.0, 'TAKEN', 'alfa', 'for 60 s', 'r'),
        (2.0, 'RECORDER', '', 'closed /bags/a', 'r'),
        (3.0, 'ASKED', 'beta', 'x', 'r'),
        (3.5, 'TAKEN', 'gamma', 'for 60 s', 'q'),
        (5.0, 'TAKEN', 'beta', 'for 60 s', 'r'),
        (6.0, 'RECORDER', '', 'closed /bags/b', 'r'),
    ]
    assert timeline.of_this_file(events, 4.0) == events[2:]
    assert timeline.of_this_file(events, 0.5) == events


@pytest.mark.req('RES-095')
def test_what_two_recordings_have_is_written_once() -> None:
    """The same fact of two files is one line; two equal facts of one file are two."""
    pen = (1.0, 'CALLED', 'alfa', 'set_pen', 'r')
    again = (1.02, 'CALLED', 'alfa', 'set_pen', 'r')
    late = (9.0, 'CALLED', 'alfa', 'set_pen', 'r')
    assert timeline.joined([[pen, again], [again, late]]) == [pen, again, late]


@pytest.mark.req('RES-054')
def test_a_real_recording(tmp_path: Path) -> None:
    """Events and commands are found by their types, and nothing else is read."""
    rosbag2_py = pytest.importorskip('rosbag2_py')
    from geometry_msgs.msg import Twist
    from rclpy.serialization import serialize_message
    from robot_reservation_interfaces.msg import ReservationEvent
    from robot_reservation_interfaces.msg import ReservationState

    path = Path(tmp_path) / 'bag'
    writer = rosbag2_py.SequentialWriter()
    writer.open(
        rosbag2_py.StorageOptions(uri=str(path), storage_id='mcap'),
        rosbag2_py.ConverterOptions('', ''),
    )
    twist = 'geometry_msgs/msg/Twist'
    topics = {
        '/r/reservation/state': timeline.STATE,
        '/r/reservation/events': timeline.EVENT,
        '/r/reservation/alfa/cmd_vel': twist,
        '/r/cmd_vel': twist,
    }
    for number, (name, kind) in enumerate(topics.items()):
        writer.create_topic(
            rosbag2_py.TopicMetadata(id=number, name=name, type=kind, serialization_format='cdr')
        )
    second = 1_000_000_000
    writer.write('/r/reservation/state', serialize_message(ReservationState()), 10 * second)
    for when, text in ((7, 'first'), (8, 'second'), (12, 'third')):
        event = ReservationEvent(kind='STEP', who='alfa', text=text)
        event.stamp.sec = when
        writer.write('/r/reservation/events', serialize_message(event), max(when, 10) * second)
    for when in (11, 11.5):
        for name in ('/r/reservation/alfa/cmd_vel', '/r/cmd_vel'):
            writer.write(name, serialize_message(Twist()), int(when * second))
    del writer
    assert timeline.read(str(path)) == [
        (7.0, 'STEP', 'alfa', 'first', 'r'),
        (8.0, 'STEP', 'alfa', 'second', 'r'),
        (11.0, 'SENT', 'alfa', 'cmd_vel: 2 messages in 0.5 s', 'r'),
        (12.0, 'STEP', 'alfa', 'third', 'r'),
    ]
