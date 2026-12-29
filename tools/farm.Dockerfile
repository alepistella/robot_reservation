# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
#
# The packages as the ROS build farm sees them: Ubuntu, colcon, and of ROS 2 only what
# rosdep reads in the package.xml files. A dependency not declared there is missing here.
#     docker build -f tools/farm.Dockerfile -t robot_reservation_farm .
#     docker run --rm robot_reservation_farm
# ROS 2 Jazzy: --build-arg ROS_DISTRO=jazzy --build-arg UBUNTU=noble

ARG ROS_DISTRO=lyrical
ARG UBUNTU=resolute
FROM ros:${ROS_DISTRO} AS sources
FROM ubuntu:${UBUNTU}
ARG ROS_DISTRO
ENV ROS_DISTRO=${ROS_DISTRO} DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y ca-certificates
COPY --from=sources /usr/share/keyrings/ /usr/share/keyrings/
COPY --from=sources /usr/share/ros-apt-source/ /usr/share/ros-apt-source/
COPY --from=sources /etc/apt/sources.list.d/ /etc/apt/sources.list.d/
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential \
      python3-colcon-common-extensions \
      python3-rosdep \
      ros-${ROS_DISTRO}-ros-workspace \
    && rosdep init && rosdep update --rosdistro ${ROS_DISTRO}

COPY . /tmp/ws/src/robot_reservation
RUN rosdep install --from-paths /tmp/ws/src --ignore-src -y
RUN useradd -m farm && chown -R farm /tmp/ws
USER farm
WORKDIR /tmp/ws
CMD ["src/robot_reservation/tools/farm.sh"]
