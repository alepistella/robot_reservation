# Requirements of `robot_reservation`

Revision 0.5.0, 2026-12-24. Status: DRAFT. It applies to the version after 0.2.0 of the package.

| Revision | Date | Change |
|---|---|---|
| 0.1.0 | 2026-12-22 | first issue, written after the first code from what it had to do; the code was then changed to meet it |
| 0.2.0 | 2026-12-22 | every requirement written with "shall", with the need it comes from and its method of verification; no behaviour changed, the identifiers are the same |
| 0.3.0 | 2026-12-22 | one statement for each identifier: sixteen requirements with a second or third statement keep the first, and the others are RES-083 to RES-098; three are written as one statement; no behaviour changed |
| 0.4.0 | 2026-12-24 | recording on request: RES-099 and RES-100 are new, RES-052 has the exception of RES-100; warning to a silent holder, RES-101; wait of the command for the connection, RES-102 |
| 0.5.0 | 2026-12-24 | a recorder with nothing to record receives no topic, RES-103; the time used at the end of a reservation, RES-104; the place in the queue kept before the session, RES-112, RES-113, exception in RES-020; the orders `run` and `report`, RES-105 to RES-111 and RES-114; sessions left out of the recordings, RES-115, exception in RES-052; a recording cut by a restart, RES-116, and one asked before the recorder is back, RES-117; what a newcomer is told: no recorder, RES-118, a library that is missing, RES-119, the session to open, RES-120 |

What the package must do. "Shall" marks what is mandatory, as BCP 14 (RFC 2119, RFC 8174) defines it. An identifier is never changed and never used again; a new requirement takes the next free number, so the numbers of a chapter are not all in a row.

Every requirement is verified by at least one automatic test that names it, `@pytest.mark.req('RES-...')`, and every test names one: `test/test_requirements.py` checks both. Methods of verification: T, test; I, inspection of the code or of a document, done by a test where one is named.

## Needs

Each requirement comes from one of the needs that the package answers.

| Id | Need |
|---|---|
| N1 | One agent at a time commands the robot; the others are refused and know why. |
| N2 | Who asks waits in a queue and is called in its turn. |
| N3 | Every use has a declared time, so that nobody keeps the robot by mistake. |
| N4 | The robot, its owner and its safety stand above the reservation and are never held by it. |
| N5 | Who did what, and when, is in the recording of the ROS 2 traffic. |
| N6 | Several robots are shared in the same way, each on its own. |
| N7 | An agent uses the reservation from another computer, with no ROS 2 on it, and a robot enters it by configuration alone. |
| N8 | The service goes on after a restart or an error, and can be maintained. |

## Queue and offers

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-001 | The node shall refuse, with the cause, a request that lacks a name, a purpose, a declared time or whether the robot moves. | N1, N3 | T |
| RES-002 | A name shall have one reservation at a time. | N2 | T |
| RES-083 | The number of a reservation shall never be used twice, as long as the state file is kept. | N2, N5 | T |
| RES-003 | The robot shall go to who asked first. | N2 | T |
| RES-084 | The answer to a request shall tell the place in the queue and the expected start, or that the start is not known. | N2 | T |
| RES-004 | The node shall give the robot only to the one it offered it to, the first of the queue, when that one takes it. | N2 | T |
| RES-085 | The node shall offer the robot to the next when an offer is not taken within `offer_time`. | N2 | T |
| RES-005 | The node shall make no offer while work asked by the last holder is under way on the robot. | N1 | T |
| RES-006 | Who waits, or is offered the robot, shall be able to leave without a reason. | N2 | T |

## Declared time

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-010 | The node shall warn the holder once before the end of its declared time. | N3 | T |
| RES-101 | The node shall tell the holder, once for each silence, when nothing of it has passed for the idle time while another request waits. | N3 | T |
| RES-011 | At the end of the declared time the node shall end the reservation by itself and offer the robot to the next. | N3 | T |
| RES-012 | The holder shall be able to ask more time, up to `maximum_time`. | N3 | T |
| RES-013 | Who waits shall be able to ask the holder to release. | N3 | T |
| RES-086 | The answer of the holder to a request of release shall be told to who asked, by name. | N3 | T |
| RES-014 | The holder shall release with the outcome in words. | N3, N5 | T |

## Owner

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-020 | The node shall offer a reservation that moves the robot only while the session of the owner is open, unless RES-112 applies. | N4 | T |
| RES-112 | When a parameter says that the holder opens the session, the node shall offer a reservation that moves the robot in its turn, also with no session open. | N1, N4 | T |
| RES-113 | The node shall refuse a command that moves the robot while no session is open. | N4 | T |
| RES-087 | The node shall end a reservation that moves the robot when the session of the owner is closed. | N4 | T |
| RES-021 | The owner shall be able to end any reservation, with a reason. | N4 | T |

## What passes

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-030 | The node shall pass to the robot only the commands of the holder. | N1 | T |
| RES-088 | The node shall refuse the command of who is not the holder, with the cause. | N1 | T |
| RES-031 | The node shall refuse a command that moves the robot to a holder that did not declare motion. | N1 | T |
| RES-032 | A service of the robot that does not answer within `service_timeout` shall be answered to its caller as a refusal, without stopping the node. | N8 | T |
| RES-033 | The gateway of the agents shall pass no command, action or false reading to the robot outside the channels. | N1, N7 | T |

## Who stands above

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-040 | The node shall never hold what acts on the robot from below. | N4 | T |
| RES-089 | The node shall suspend the holder when something acts on the robot from below. | N4 | T |
| RES-041 | After a suspension the node shall pass the commands again only when nobody acts from below and the holder says so. | N4 | T |
| RES-090 | The declared time shall go on during a suspension. | N3, N4 | T |
| RES-042 | The request of the stop shall pass for everybody at any moment. | N4 | T |
| RES-043 | A stop asked by the holder shall be its own to release. | N4 | T |
| RES-091 | A stop that the holder did not ask shall be released only from below, or by the holder when the owner allows it. | N4 | T |

## Timeline and recording

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-050 | The node shall publish every fact as an event with time, kind, name and words, numbered. | N5 | T |
| RES-104 | The event of the end of a reservation that had the robot shall tell the time used and the time asked. | N5 | T |
| RES-092 | The node shall give the events after a given number to who asks later. | N5 | T |
| RES-051 | The holder shall be able to write its steps, results and anomalies in the timeline. | N5 | T |
| RES-052 | The node shall record in one file from the start to the end of the session, or of a reservation outside a session, unless RES-100 or RES-115 leaves it out. | N5 | T |
| RES-099 | On request the node shall start and end a recording that needs no reservation, and refuse the start when something is recorded already. | N5 | T |
| RES-118 | The node shall refuse the start of RES-099 when no recorder is named in the parameters, telling the cause. | N5, N7 | T |
| RES-100 | The node shall leave out of the recordings the reservations outside a session, when a parameter says so. | N5 | T |
| RES-115 | When a parameter says so, the node shall not record a session for being open. | N5 | T |
| RES-053 | The node shall tell once for each recording a recorder that is missing, refuses, is silent or stops. | N5, N8 | T |
| RES-093 | The node shall try again a recorder that failed. | N5, N8 | T |
| RES-094 | The reservations shall go on when the recorder fails or is missing. | N8 | T |
| RES-103 | While nothing is to be recorded, the node shall stop a recorder that is in pause, so that it receives no topic. | N8 | T |
| RES-054 | The command `timeline` shall tell, from one or several recordings, who asked, commanded and was refused, and when. | N5, N6 | T |
| RES-095 | The command `timeline` shall tell each fact once and leave out the facts of an earlier recording. | N5 | T |

## Restart and errors

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-060 | After a restart of the node the holder, the queue, the session, the stop and the recording shall go on, with the time left; RES-116 tells when a recording does not. | N8 | T |
| RES-116 | After a restart of the node, a recording that was asked by RES-099 shall go on only if its file is still being written; else it shall start only when it is asked again, and the timeline shall tell it. | N5, N8 | T |
| RES-117 | A recording asked by RES-099 after a restart of the node, before the recorder has told whether the file of before is still being written, shall be accepted as a new request and shall be recorded when the recorder answers. | N5, N8 | T |
| RES-061 | Each state machine shall follow the rules of construction of DESIGN.md. | N8 | I, T |
| RES-096 | The tables of states and transitions of DESIGN.md shall be those of the code. | N8 | T |
| RES-062 | After an error inside, the node shall leave nobody with the robot, pass nothing and close the session. | N4, N8 | T |

## Several robots

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-070 | Each robot shall have a reservation of its own: holder, queue, session, recording. | N6 | T |

## Configuration and command

| Id | Requirement | Need | Method |
|---|---|---|---|
| RES-080 | The commands of the robot and what acts from below shall be listed in parameters. | N7 | T |
| RES-097 | The node shall not start with a wrong line of the parameters, telling the cause. | N7 | T |
| RES-081 | The command `reservation` shall work on a computer without ROS 2. | N7 | T |
| RES-098 | The exit status of the command `reservation` shall tell what happened: done, refused, wrong words, robot not there, command not working. | N7 | T |
| RES-102 | The command `reservation` shall wait no more than 5 s for the connection to the robot. | N7 | T |
| RES-119 | When the library that it needs is not installed, the command `reservation` shall tell the order that installs it. | N7 | T |
| RES-120 | The answer to a request that waits for the session shall tell the order that opens it. | N7 | T |
| RES-082 | `reserve` and `watch` shall end when there is something for the agent to do. | N7 | T |
| RES-105 | The command `reservation run` shall start the given program only when it has the robot and its commands pass. When the robot is given suspended, it shall release it and end as not started. | N7 | T |
| RES-106 | The command `reservation run` shall release the robot when the program ends, with its exit status in the outcome, after it has ended what the program left in its process group. A reservation already over, as after the close of the session by the program, is no error. | N7 | T |
| RES-107 | When the reservation ends before the program, for a cause other than the close of the session, `reservation run` shall end the program and its process group: SIGTERM, 10 s, SIGKILL. | N7 | T |
| RES-108 | When `reservation run` is told to stop by SIGINT, SIGTERM or SIGHUP, it shall end the program first and release the robot after. | N7 | T |
| RES-109 | The exit status of `reservation run` shall be the one of the program, 128 and the number of the signal when a signal ended it; 124 when RES-107 ended it; the one of RES-098 when it did not start. | N7 | T |
| RES-111 | The program of `reservation run` shall find in its environment the robot and the name of the holder, so that `extend` and `note` work in it with no other word. | N7 | T |
| RES-110 | The command `reservation report` shall tell, from the events that the node keeps, the time asked, used and waited of each name, and the time in which the robot was free, and from when the events count. | N7 | T |
| RES-114 | `reservation run` shall write the warning of the end of the time in its own output. | N7 | T |

Checked against: ISO/IEC/IEEE 29148:2018 and BCP 14 (RFC 2119, RFC 8174), 2026-12-24. Deviations: the needs are stated here and not in a separate document.
