#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
#
# Every check of the packages: style, shell scripts, types, unit tests, system tests of the node
# on ROS 2, coverage, and the demo to its end. The exit status is the number of
# failed steps. It runs in the image of the Dockerfile:
#     docker build -t robot_reservation . && docker run --rm robot_reservation tools/check.sh

set -u
cd "$(dirname "${BASH_SOURCE[0]}")/../robot_reservation" || exit 1
WORK="$(mktemp -d)"
FAILED=0
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
step() {
    local name="$1"
    shift
    if "$@"; then echo "PASS  $name"; else
        echo "FAIL  $name"
        FAILED=$((FAILED + 1))
    fi
}

# shellcheck disable=SC2317,SC2329  # called through step
system_tests() {
    # each test in a ROS domain of its own, four at a time
    local names name domain=100 status=0
    names="$(grep -o '^def test_[a-z_]*' test/test_ros_reservation.py | cut -c5-)"
    for name in $names; do
        domain=$((domain + 1))
        ROS_DOMAIN_ID=$domain python3 -m pytest -q -p no:cacheprovider \
            "test/test_ros_reservation.py::$name" > "$WORK/$name.log" 2>&1 &
        [ $((domain % 4)) -eq 0 ] && wait
    done
    wait
    for name in $names; do
        grep -qE '^[0-9]+ passed' "$WORK/$name.log" || {
            tail -40 "$WORK/$name.log"
            status=1
        }
    done
    echo "system tests: $(echo "$names" | wc -l)"
    return "$status"
}

story() {
    # the demo to its end, and in its recording how many times something was told
    ROS_DOMAIN_ID=$1 ../tools/demo.sh "$2" "$WORK/demo_$2" > "$WORK/demo_$2.txt"
    cat "$WORK/demo_$2.txt"
    [ "$(grep -cE "$3" "$WORK/demo_$2.txt")" -eq "$4" ]
}

demo() {
    # each agent draws in its turn; one forgets and one is gone; one meets the wall
    story 91 turns 'RELEASED .*figure drawn' 3 &
    local turns=$!
    story 92 time 'ANSWERED|EXPIRED|RELEASED .*figure drawn' 4 &
    local time=$!
    story 93 guard 'SUSPENDED|CLEARED|RESUMED|RELEASED .*back' 4 &
    wait $! && wait $time && wait $turns
}

# shellcheck disable=SC2317,SC2329  # called through step
report() {
    (cd "$WORK" && python3 -m coverage combine -q --rcfile="$WORK/coveragerc" &&
        python3 -m coverage report --fail-under=90 --rcfile="$WORK/coveragerc")
}

step 'lint (flake8, ROS 2 style)' python3 -m flake8 .
step 'shell scripts (ShellCheck)' shellcheck ../tools/check.sh ../tools/demo.sh ../tools/farm.sh
step 'types (mypy)' python3 -m mypy --config-file setup.cfg robot_reservation

# the coverage follows the node into the process that the system tests start
cat > "$WORK/coveragerc" << END
[run]
branch = True
parallel = True
source_pkgs = robot_reservation
data_file = $WORK/.coverage
[paths]
source =
    robot_reservation
    */site-packages/robot_reservation
    */robot_reservation/robot_reservation
END
export COVERAGE_PROCESS_START="$WORK/coveragerc"
echo 'import coverage; coverage.process_startup()' > /usr/lib/python3/dist-packages/zz_coverage.pth
(demo > "$WORK/demo.out" 2>&1; echo $? > "$WORK/demo.status") &
# by name: a plugin of ROS 2 makes pytest forget --ignore
mapfile -t UNIT_TESTS < <(find test -name 'test_*.py' ! -name 'test_ros_*' | sort)
step 'unit tests' python3 -m pytest -q -p no:cacheprovider "${UNIT_TESTS[@]}"
step 'system tests on ROS 2' system_tests
wait # the demo may have been waited for by the system tests already
cat "$WORK/demo.out"
step 'demo' test "$(cat "$WORK/demo.status")" -eq 0
step 'coverage' report
echo "failed steps: $FAILED"
exit $FAILED
