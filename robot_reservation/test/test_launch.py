# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Tests of the launch file: one robot and several. They need ROS 2."""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip('launch_ros')  # 'launch' would also be the directory of the package
launch = pytest.importorskip('launch')

FILE = Path(__file__).parents[1] / 'launch' / 'reservation.launch.py'


def nodes(**arguments: str) -> list[Any]:
    """Return the nodes that the launch file starts with these arguments."""
    spec = importlib.util.spec_from_file_location('reservation_launch', FILE)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    context = launch.LaunchContext()
    for action in module.generate_launch_description().entities[:-1]:
        name = action.name
        default = action.default_value
        words = ''.join(part.perform(context) for part in default) if default else ''
        context.launch_configurations[name] = arguments.get(name, words)
    return module.start(context)


def told(node: Any) -> dict[str, Any]:
    """Return the parameters that the launch file writes itself, after those of the config."""
    found: dict[str, Any] = {}
    for part in node._Node__parameters:
        if isinstance(part, dict):
            for name, value in part.items():
                text = getattr(value, 'value', value)
                if isinstance(text, (list, tuple)):
                    text = ''.join(getattr(word, 'text', str(word)) for word in text)
                found[''.join(word.text for word in name)] = str(text).removesuffix('\n...\n')
    return found


def namespace(node: Any) -> str:
    """Return the namespace of a node, as it was written."""
    parts = node._Node__node_namespace
    return ''.join(part.text for part in parts) if isinstance(parts, (list, tuple)) else parts


@pytest.mark.req('RES-070', 'RES-033')
def test_one_robot() -> None:
    """One robot has one reservation, and a gateway that shows only what it may."""
    desk, gateway = nodes(
        config='x.yaml', namespace='r1', readings='odom /diagnostics', free_services='halt'
    )
    assert namespace(desk) == 'r1'
    lists = told(gateway)
    assert lists['topics_sub_glob'] == "['/r1/odom', '/diagnostics', '/r1/reservation/*']"
    assert lists['topics_pub_glob'] == "['/r1/reservation/*/*']"
    assert lists['services_glob'] == "['/r1/reservation/*', '/r1/halt']"
    assert lists['topics_glob'] == lists['actions_glob'] == lists['params_glob'] == '[]'


@pytest.mark.req('RES-080')
def test_the_config_is_not_covered() -> None:
    """What is not told to the launch file stays as the config says."""
    assert told(nodes(config='x.yaml')[0]) == {}
    assert told(nodes(config='x.yaml', recorder='/rec')[0]) == {'recorder': '/rec'}


@pytest.mark.req('RES-070')
def test_several_robots() -> None:
    """Each robot has a name, a file and a directory of its own; the gateway is one."""
    made = nodes(
        config='x.yaml', namespace='r1 r2', state_file='/s/a.json', recorder='rec',
        recording_directory='/bags',
    )  # fmt: skip
    assert [namespace(node) for node in made[:2]] == ['r1', 'r2']
    assert [told(node) for node in made[:2]] == [
        {
            'state_file': '/s/%s/a.json' % robot,
            'recorder': 'rec',
            'recording_directory': '/bags/' + robot,
        }
        for robot in ('r1', 'r2')
    ]
    assert "'/r2/reservation/*/*'" in told(made[2])['topics_pub_glob']
    assert len(nodes(config='x.yaml', namespace='r1 r2', gateway='false')) == 2


@pytest.mark.req('RES-070')
def test_robots_do_not_share_a_recorder() -> None:
    """One recorder writes one file: two robots cannot start and stop the same."""
    with pytest.raises(ValueError, match='recorder'):
        nodes(config='x.yaml', namespace='r1 r2', recorder='/rosbag2_recorder')
