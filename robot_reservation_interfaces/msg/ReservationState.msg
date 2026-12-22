# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
# Who has the robot and who waits for it.

uint8 FREE=0         # nobody has the robot
uint8 OFFERED=1      # offered to the holder, who has not taken it yet
uint8 ACTIVE=2       # the commands of the holder pass
uint8 SUSPENDED=3    # something above the reservation acted: the commands of the holder wait

builtin_interfaces/Time stamp
uint8 status
bool session_open                       # the owner has opened a session: the robot may move
bool recording                          # the recorder answered that it is recording
string[] above                          # what stands above the reservation and is acting now
Reservation holder                      # valid when status is not FREE
Reservation[] queue                     # first come, first served
