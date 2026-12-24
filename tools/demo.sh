#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
#
# The demo with no screen: the agents, one turtle, then the timeline read from the
# recording. It ends by itself.
#     tools/demo.sh [turns|time|guard] [directory]

STORY="${1:-turns}"
DIRECTORY="${2:-/tmp/robot_reservation_demo/$STORY}"
LOG="/tmp/demo_$STORY.log"
ros2 launch robot_reservation demo.launch.py story:="$STORY" recording:="$DIRECTORY" > "$LOG" 2>&1 &
LAUNCH=$!
echo "story: $STORY, less than a minute"
for _ in $(seq 120); do
    grep -q 'RECORDER.*closed' "$LOG" && break
    kill -0 "$LAUNCH" 2> /dev/null || break
    sleep 1
done
kill -TERM "$LAUNCH"
wait "$LAUNCH" 2> /dev/null
grep -q 'RECORDER.*closed' "$LOG" || {
    echo "the demo did not come to its end; what it wrote:"
    cat "$LOG"
    exit 1
}
for file in "$DIRECTORY"/2*; do
    if [ -d "$file" ]; then
        ros2 run robot_reservation timeline "$file"
        exit
    fi
done
echo "no recording in $DIRECTORY"
exit 1
