# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Demo: agents that want the same turtle at the same moment.

Arguments
    reservation  true: each one waits its turn; false: they all drive together
    story        turns: each one draws in its turn; time: one forgets to release, one
                 stops working; guard: a program of the robot acts from below
    recording    directory of the recording of the session

At the end, who did what and when is in the recording:
    ros2 run robot_reservation timeline <recording>/<file>
"""

import importlib.util
import os
from pathlib import Path
import time

from ament_index_python.packages import get_package_share_directory
from launch import LaunchContext
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import ExecuteProcess
from launch.actions import IncludeLaunchDescription
from launch.actions import LogInfo
from launch.actions import OpaqueFunction
from launch.actions import SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

SPACE = 'turtle1'  # the turtle has its commands in this namespace


def agent(who: str, *words: str) -> Node:
    """Return one agent of the demo."""
    return Node(
        package='robot_reservation',
        executable='demo_agent',
        namespace=SPACE,
        arguments=[who, *words],
        output='screen',
    )


def start(context: LaunchContext) -> list:
    """Return what the demo starts."""
    parts: list = [Node(package='turtlesim', executable='turtlesim_node', output='screen')]
    names = ('alfa', 'beta', 'gamma')
    if LaunchConfiguration('reservation').perform(context).lower() != 'true':
        return parts + [agent(who, '--direct') for who in names]
    story = LaunchConfiguration('story').perform(context)
    who_plays = ('alfa', 'guard', 'owner') if story == 'guard' else (*names, 'owner')
    share = get_package_share_directory('robot_reservation')
    directory = LaunchConfiguration('recording').perform(context)
    os.makedirs(directory, exist_ok=True)
    config = Path(share, 'config', 'turtlesim.yaml').read_text()
    if importlib.util.find_spec('turtlesim_msgs'):  # newer distributions
        config = config.replace('turtlesim/srv/', 'turtlesim_msgs/srv/')
    Path(directory, 'config.yaml').write_text(config)
    recorder = ['ros2', 'bag', 'record', '--all-topics', '--start-paused']
    recorder += ['--output', os.path.join(directory, 'idle'), '--disable-keyboard-controls']
    return [
        *parts,
        LogInfo(msg='recording in ' + directory),
        ExecuteProcess(cmd=recorder, output='log'),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(share, 'launch', 'reservation.launch.py')),
            launch_arguments={
                'namespace': SPACE,
                'config': os.path.join(directory, 'config.yaml'),
                'readings': 'pose',
                'recorder': '/rosbag2_recorder',
                'recording_directory': directory,
            }.items(),
        ),
        *[agent(who, '--story', story) for who in who_plays],
    ]


def generate_launch_description() -> LaunchDescription:
    """Return the description of the demo."""
    directory = time.strftime('/tmp/robot_reservation_demo/%Y%m%d_%H%M%S')  # noqa: S108
    return LaunchDescription(
        [
            DeclareLaunchArgument('reservation', default_value='true'),
            DeclareLaunchArgument('story', default_value='turns'),
            DeclareLaunchArgument('recording', default_value=directory),
            # the demo stays on this computer: another one on the network is another turtle
            SetEnvironmentVariable('ROS_AUTOMATIC_DISCOVERY_RANGE', 'LOCALHOST'),
            OpaqueFunction(function=start),
        ]
    )
