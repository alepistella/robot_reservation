# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Installation of the package robot_reservation (ament_python)."""

from setuptools import find_packages
from setuptools import setup

PACKAGE = 'robot_reservation'

setup(
    name=PACKAGE,
    version='0.3.1',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + PACKAGE]),
        ('share/' + PACKAGE, ['package.xml']),
        ('share/' + PACKAGE + '/config', ['config/turtlesim.yaml']),
        (
            'share/' + PACKAGE + '/launch',
            ['launch/demo.launch.py', 'launch/reservation.launch.py'],
        ),
    ],
    install_requires=['setuptools'],
    # The command for the agents runs on a computer without ROS 2.
    # With 'test', colcon runs the tests with pytest; without, with unittest, that finds none.
    extras_require={'command': ['roslibpy>=2.1,<3'], 'test': ['pytest']},
    zip_safe=True,
    maintainer='Alessandro Pistella',
    maintainer_email='pistella.alessandro@gmail.com',
    description='Exclusive use of a robot for agents that test it in parallel.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'reservation_node = robot_reservation.node:main',
            'reservation = robot_reservation.command:main',
            'timeline = robot_reservation.timeline:main',
            'demo_agent = robot_reservation.demo_agent:main',
        ],
    },
)
