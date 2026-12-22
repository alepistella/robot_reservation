# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
Start the reservation beside a robot that already runs, or beside several.

Arguments
    config      file of the parameters of the node: the commands of the robot (required)
    namespace   namespace of the robot; several, with spaces, for several robots: each
                has a reservation of its own, with its queue, and the same commands
    state_file  file kept for a restart; with several robots, one in a directory for each.
                This one and the next two may be in the config as well, for one robot
    recorder    node of rosbag2 to start and stop, empty for none; with several robots a
                name with no slash before it, and a recorder in each namespace
    recording_directory  where it writes, one file for each session; with
                several robots, a directory for each
    readings    topics that the agents may read, as names in the namespace, with spaces
    free_services  services that the agents may call with no reservation: the stop
    gateway     true: WebSocket gateway of the agents
    port        its port

The gateway of the agents shows the desk and the channels of the reservation,
the readings and the free services. The commands and the actions of the robot are
not in its lists: from there a command passes only through a channel.
"""

import os

from launch import LaunchContext
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

READINGS = 'odom joint_states imu/* scan battery_state'


def start(context: LaunchContext) -> list[Node]:
    """Return the nodes, with the arguments read."""
    names = ('namespace', 'config', 'state_file', 'recorder', 'recording_directory')
    names += ('readings', 'free_services', 'gateway', 'port')
    value = {name: LaunchConfiguration(name).perform(context) for name in names}
    robots = value['namespace'].split() or ['']
    if len(robots) > 1 and value['recorder'].startswith('/'):
        raise ValueError('several robots cannot share the recorder ' + value['recorder'])

    def own(path: str, robot: str) -> str:
        """Return the path of the file of one robot."""
        directory, name = os.path.split(path)
        return os.path.join(directory, robot, name) if path and len(robots) > 1 else path

    read, written, services = [], [], []
    for robot in robots:
        root = ('/' + robot.strip('/')).rstrip('/')
        read += [
            name if name.startswith('/') else root + '/' + name
            for name in value['readings'].split()
        ]
        read += [root + '/reservation/*']
        written += [root + '/reservation/*/*']  # the channels, and not the state or the events
        services += [root + '/reservation/*']
        services += [root + '/' + name for name in value['free_services'].split()]
    directory = value['recording_directory']

    def given(robot: str) -> dict[str, str]:
        """Return what was told here; for one robot the rest is as the config says."""
        told = {
            'state_file': own(value['state_file'], robot),
            'recorder': value['recorder'],
            'recording_directory': os.path.join(directory, robot)
            if directory and len(robots) > 1
            else directory,
        }
        return {name: text for name, text in told.items() if text or len(robots) > 1}

    nodes = [
        Node(
            package='robot_reservation',
            executable='reservation_node',
            namespace=robot,
            parameters=[
                value['config'],
                *([given(robot)] if given(robot) else []),
            ],
            respawn=True,
            respawn_delay=2.0,
            output='screen',
        )
        for robot in robots
    ]
    if value['gateway'].lower() == 'true':
        nodes.append(
            Node(
                package='rosbridge_server',
                executable='rosbridge_websocket',
                name='gateway_of_the_agents',
                namespace=robots[0] if len(robots) == 1 else '',
                parameters=[
                    {
                        'port': int(value['port']),
                        # Text on purpose: the gateway reads these lists itself.
                        'topics_glob': ParameterValue('[]', value_type=str),
                        'topics_sub_glob': ParameterValue(str(read), value_type=str),
                        'topics_pub_glob': ParameterValue(str(written), value_type=str),
                        'actions_glob': ParameterValue('[]', value_type=str),
                        'services_glob': ParameterValue(str(services), value_type=str),
                        'params_glob': ParameterValue('[]', value_type=str),
                    }
                ],
                respawn=True,
                respawn_delay=2.0,
                output='screen',
            )
        )
    return nodes


def generate_launch_description() -> LaunchDescription:
    """Return the description of the reservation and of the gateway of the agents."""
    return LaunchDescription(
        [
            DeclareLaunchArgument('namespace', default_value=''),
            DeclareLaunchArgument('config'),
            DeclareLaunchArgument('state_file', default_value=''),
            DeclareLaunchArgument('recorder', default_value=''),
            DeclareLaunchArgument('recording_directory', default_value=''),
            DeclareLaunchArgument('readings', default_value=READINGS),
            DeclareLaunchArgument('free_services', default_value=''),
            DeclareLaunchArgument('gateway', default_value='true'),
            DeclareLaunchArgument('port', default_value='9091'),
            OpaqueFunction(function=start),
        ]
    )
