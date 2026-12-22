# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
# One reservation of the robot: who asked it, what for and for how long.
# A time of zero means not known or not yet.

uint32 id                               # number of the reservation, not used twice while the state file is kept
string who                              # name of the one who asked, as in the name of its channel
string purpose                          # what the robot is needed for
bool moves                              # the robot will move
builtin_interfaces/Duration declared    # time asked, extensions included
builtin_interfaces/Time requested       # when it was asked
builtin_interfaces/Time start           # when it was taken; for one in the queue, when it is expected
builtin_interfaces/Time end             # when the declared time is over
