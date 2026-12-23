#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
#
# Decodes every video and animation of docs from the first to the last picture. A file may open
# and still be damaged inside. The exit status is the number of damaged files.
#     tools/check_videos.sh            needs ffmpeg; FFMPEG=<path> for one that is not in the PATH

set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
FFMPEG="${FFMPEG:-ffmpeg}"
"$FFMPEG" -version > /dev/null || exit 1
FAILED=0
for file in docs/videos/*.mp4 docs/images/*.gif; do
    if told="$("$FFMPEG" -nostdin -v error -i "$file" -f null - 2>&1)" && [ -z "$told" ]; then
        echo "PASS  $file"
    else
        echo "FAIL  $file: $(echo "$told" | wc -l | tr -d ' ') errors, the first: ${told%%$'\n'*}"
        FAILED=$((FAILED + 1))
    fi
done
echo "damaged files: $FAILED"
exit "$FAILED"
