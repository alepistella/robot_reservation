# Videos

The introduction is a cartoon. Every other scene is drawn from the recording of a run on turtlesim, whose turtle is drawn as a rover. No sound. Speeds are written on the scenes.

| Scene | What it shows | Length | Files | Make the same run |
|---|---|---|---|---|
| Introduction | one agent works well with the robot; then six command it together, and it hits a wall | 23 s | [wide](0_intro_wide.mp4), [portrait](0_intro_portrait.mp4) | |
| Problem | three agents publish on `cmd_vel` together | 14 s | [wide](1_problem_wide.mp4), [portrait](1_problem_portrait.mp4) | `ros2 launch robot_reservation demo.launch.py reservation:=false` |
| Reserved | the node takes the requests, passes the holder and stops the others | 23 s | [wide](2_reserved_wide.mp4), [portrait](2_reserved_portrait.mp4) | `tools/demo.sh turns` |
| Time | one forgets to release and is asked to; one stops working and its time ends | 29 s | [wide](3_time_wide.mp4), [portrait](3_time_portrait.mp4) | `tools/demo.sh time` |
| Guard | a program of the robot acts directly, and is not blocked | 22 s | [wide](4_guard_wide.mp4), [portrait](4_guard_portrait.mp4) | `tools/demo.sh guard` |
| Timeline | who did what and when, read from the recording | 12 s | [wide](5_timeline_wide.mp4), [portrait](5_timeline_portrait.mp4) | the end of each `tools/demo.sh` |
| Try it | the four commands to try the package | 8 s | [wide](6_tryit_wide.mp4), [portrait](6_tryit_portrait.mp4) | |

Wide is 1920x1080, portrait is 1080x1350. The scripts run in the image of the repository: `docker run --rm robot_reservation tools/demo.sh time`. Licence: Apache-2.0, as the code.
