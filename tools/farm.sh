#!/bin/sh
# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
#
# The build and the test of the ROS build farm, with its own options. It runs in the
# image of farm.Dockerfile. The exit status is not zero when a test fails or none is found.

set -e
# shellcheck source=/dev/null
. "/opt/ros/$ROS_DISTRO/setup.sh"
RESULTS=/tmp/ws/test_results
run() {
    verb="$1"
    shift
    colcon "$verb" --build-base build_isolated --install-base install_isolated \
        --test-result-base "$RESULTS" --event-handlers console_direct+ --executor sequential "$@"
}
run build
run build --cmake-args -DBUILD_TESTING=1 --cmake-target tests --cmake-target-skip-unavailable
run test
colcon test-result --test-result-base "$RESULTS" --all
