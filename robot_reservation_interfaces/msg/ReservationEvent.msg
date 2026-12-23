# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
# One fact of the life of the robot under test. The sequence of these messages
# is the timeline of a session.

string ASKED=ASKED
string OFFERED=OFFERED
string TAKEN=TAKEN
string NOT_TAKEN=NOT_TAKEN
string EXTENDED=EXTENDED
string RELEASE_ASKED=RELEASE_ASKED
string ANSWERED=ANSWERED
string SUSPENDED=SUSPENDED
string CLEARED=CLEARED
string RESUMED=RESUMED
string WARNED=WARNED
string RELEASED=RELEASED
string EXPIRED=EXPIRED
string ENDED=ENDED
string CANCELLED=CANCELLED
string SESSION_OPENED=SESSION_OPENED
string SESSION_CLOSED=SESSION_CLOSED
string STOP_RELEASE_ALLOWED=STOP_RELEASE_ALLOWED
string ABOVE=ABOVE
string CALLED=CALLED
string REFUSED=REFUSED
string RECORDER=RECORDER
string RECORDING_ASKED=RECORDING_ASKED
string RECORDING_END_ASKED=RECORDING_END_ASKED
string RESTARTED=RESTARTED
string STEP=STEP
string RESULT=RESULT
string ANOMALY=ANOMALY

uint32 sequence                         # one more at each event, from 1 at every start of the service
builtin_interfaces/Time stamp
string kind                             # one of the constants
uint32 id                               # reservation it is about, 0 for none
string who                              # its owner, empty for none
string text                             # in words
