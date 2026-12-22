# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
#
# The packages built on a clean ROS 2, with what the demo and the checks need.
#     docker build -t robot_reservation .
#     docker run --rm robot_reservation                  the demo, then its timeline
#     docker run --rm robot_reservation tools/check.sh   every check

ARG ROS_DISTRO=jazzy
FROM ros:${ROS_DISTRO}
ARG ROS_DISTRO

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3-coverage \
      python3-flake8 \
      python3-flake8-docstrings \
      python3-mypy \
      python3-pytest \
      ros-${ROS_DISTRO}-ament-flake8 \
      ros-${ROS_DISTRO}-rosbag2-storage-default-plugins \
      ros-${ROS_DISTRO}-rosbridge-server \
      ros-${ROS_DISTRO}-turtlesim \
      shellcheck \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /ws/src/robot_reservation
COPY . .
RUN . /opt/ros/${ROS_DISTRO}/setup.sh && cd /ws && colcon build --cmake-args -DBUILD_TESTING=OFF
RUN printf '#!/bin/bash\n. /ws/install/setup.bash\nexec "$@"\n' > /entrypoint.sh && chmod +x /entrypoint.sh

ENV QT_QPA_PLATFORM=offscreen
ENTRYPOINT ["/entrypoint.sh"]
CMD ["tools/demo.sh"]
