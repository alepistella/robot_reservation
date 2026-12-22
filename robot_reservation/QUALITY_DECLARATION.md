# Quality declaration of `robot_reservation`

Version 0.1.0, against REP 2004 (package quality categories). Date of the declaration: 2026-12-22.

## Claim

The package claims **Quality Level 4**. Level 3 asks for a stable version, 1.0.0 or above.

| # | Subject | State of the package | Satisfies the text of |
|---|---|---|---|
| 1 | Version | 0.1.0, semantic versioning: below 1.0.0 | Level 4 only |
| 1.iii | Public interface declared | the README: topics, services, parameters, command | Level 1 |
| 2 | Change control | pull requests with every check, signed off (`CONTRIBUTING.md`) | Level 4 only |
| 3 | Documentation | README, design, requirements; comments in the sources; licence and copyright in every file | Level 1 |
| 4.i | Tests | unit tests of the state machines, of the parameters, of the file, of the timeline and of the command; system tests of the node on ROS 2 with a robot made by the test; the three stories of the demo, run to their end and read back from their recordings; every requirement of `REQUIREMENTS.md` named by a test, coverage held above 90% | Level 3 |
| 4.v | Style and static analysis | flake8 with pydocstyle, mypy with no untyped definition, ShellCheck on the scripts, licence and author of every file by REUSE 3.3: no finding | Level 3 |
| 5 | Dependencies | `rclpy`, `rcl_interfaces`, `rosidl_runtime_py`, `launch`, `rosbag2_interfaces`, `rosbag2_py`, `rosbridge_server`, `turtlesim` for the demo; `roslibpy` only for the command | not examined |
| 6 | Platforms | ROS 2 Jazzy and Lyrical, arm64, in a container; the command also on macOS | Level 4 only |
| 7 | Security | `SECURITY.md` at the root of the repository | Level 2 |

## What is not claimed

The evidence is from simulated robots. The service is no safety function: the stop and the time-out of the commands are of the robot, and this package does not replace them.

Status: CHECKED.

Checked against: REP 2004 (active), 2026-12-22, basis: working knowledge. Deviations: the requirements are grouped by chapter.
