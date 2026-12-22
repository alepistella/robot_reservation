# Quality declaration of `robot_reservation_interfaces`

Version 0.1.0, against REP 2004 (package quality categories). Date of the declaration: 2026-12-22.

## Claim

The package claims **Quality Level 4**. Level 3 asks for a stable version, 1.0.0 or above.

| # | Subject | State of the package | Satisfies the text of |
|---|---|---|---|
| 1 | Version | 0.1.0, semantic versioning: below 1.0.0 | Level 4 only |
| 1.iii | Public interface declared | the definition files | Level 1 |
| 2 | Change control | pull requests with every check, signed off (`CONTRIBUTING.md`) | Level 4 only |
| 3 | Documentation | README; comments in the sources; licence and copyright in every file | Level 1 |
| 4.i | Tests | every definition is used by the system tests of `robot_reservation` | Level 3 |
| 4.v | Style and static analysis | checked by the interface generator at every build | Level 3 |
| 5 | Dependencies | `builtin_interfaces`, `rosidl_default_runtime` | Level 1 |
| 6 | Platforms | ROS 2 Jazzy and Lyrical, arm64, in a container | Level 4 only |
| 7 | Security | `SECURITY.md` at the root of the repository | Level 2 |

## What is not claimed

The evidence is from simulated robots. The service is no safety function: the stop and the time-out of the commands are of the robot, and this package does not replace them.

Status: CHECKED.

Checked against: REP 2004 (active), 2026-12-22, basis: working knowledge. Deviations: the requirements are grouped by chapter.
