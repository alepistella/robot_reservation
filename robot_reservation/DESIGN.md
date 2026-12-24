# Design of `robot_reservation`

Revision 0.4.0, 2026-12-24. Status: DRAFT. It applies to the version after 0.2.0 of the package.

| Revision | Date | Change |
|---|---|---|
| 0.1.0 | 2026-12-22 | first issue, with the three state machines |
| 0.2.0 | 2026-12-22 | revision, status and record of the check added; no change of the design |
| 0.3.0 | 2026-12-24 | recording on request; warning to a silent holder |
| 0.4.0 | 2026-12-24 | a recorder at rest receives no topic; the turn of a reservation that moves, before the session |

One node for each robot. The node is a ticker, every 0.1 s, of three state machines and their face on ROS. No call waits.

| File | Content | State machine |
|---|---|---|
| `rules.py` | holder, queue, session, who stands above | `Reservations` |
| `recorder.py` | start and stop of the rosbag2 recorder | `Recorder` |
| `channels.py` | the commands of the agents to the robot, and who acts on it from below | `Channels` |
| `machine.py` | base class of the three | |
| `states.py` | every state and every transition | |
| `node.py` | parameters, services, topics, timer, state file | |
| `settings.py`, `store.py` | reading of the parameters, file of a restart | |
| `command.py`, `timeline.py` | programs of their own: the command of the agents, the reading of a recording | |

## Rules of construction

1. A machine runs one state for each call of `loop_manager`, and returns.
2. The state changes in one function, `change_machine_state`: exit actions, new state, enter actions.
3. A transition that is not in `states.py` is refused and is an error.
4. A mode is a state, never a flag. What stays a variable is an input written by others, a time, or a copy of what was sent.
5. An error frees the resources and goes to `ERROR`; after a wait the machine starts again from `INIT`. Beyond the retries it stays in `FAILURE` for a time, then starts again.
6. A state that waits for something has it in its name.

One difference from a machine that only takes requests in a queue: `request`, `take`, `release` and the other acts change the state of `Reservations` at once, because a ROS service must carry the answer. They run in the thread of the ticker.

Three more differences, on purpose:

- the news of who acts from below (`set_above`, `set_stop`) also change the state at once: a command of the holder that arrives in the same tenth of a second must not pass;
- `failure_told`, `_may_be_open` and `_at_rest` of the recorder are memory of what was said and asked, across several states, and not modes;
- the state file is written to the disk in the ticker, at each event: it is small, and events are few.

The ticker and the time-outs run on a clock that nobody moves: a correction of the clock of the robot does not stop them.

## States

Every machine starts in `INIT` (0), which goes to `SETUP`. From any state it may go to `ERROR` (99999), from there to `INIT` or to `FAILURE` (10000), and from `FAILURE` to `INIT`.

### `Reservations`

| Number | State | Work | May go to |
|---|---|---|---|
| 10 | SETUP | go on from the state file, or start with nobody | IDLE, OFFERED, ACTIVE, SUSPENDED, WAIT_FOR_RESUME |
| 20 | IDLE | nobody has the robot: offer it to the first of the queue that may have it: with no session open, one that moves the robot is passed over, unless `offer_before_session` | OFFERED |
| 30 | OFFERED | wait for `take`, no longer than `offer_time` | IDLE, ACTIVE |
| 40 | ACTIVE | the commands of the holder pass; warn, then end the time; tell a holder that is silent while somebody waits | IDLE, SUSPENDED |
| 50 | SUSPENDED | somebody acts from below: nothing passes, the time goes on | IDLE, WAIT_FOR_RESUME |
| 55 | WAIT_FOR_RESUME | nobody acts any more: nothing passes until the holder says `resume` | IDLE, ACTIVE, SUSPENDED |

An error leaves nobody with the robot, an empty queue and the session closed, and is in the timeline as `RESTARTED`. The topic `state` tells SUSPENDED for 50 and 55, FREE for every state with no holder.

### `Recorder`

| Number | State | Work | May go to |
|---|---|---|---|
| 10 | SETUP | make the clients | IDLE, WAIT_FOR_RECORDER |
| 15 | WAIT_FOR_RECORDER | the node or the recorder has just started: ask whether it writes, a file of before or one of others, or is in pause | IDLE, STOP_BEFORE, RECORDING |
| 20 | IDLE | wait until something is to be recorded, or a recorder starts | WAIT_FOR_RECORDER, STOP_BEFORE |
| 30 | STOP_BEFORE | close what is being written for others, or end the pause of a recorder that has nothing to record | IDLE, RESUME |
| 32 | RESUME | take the recorder out of its pause | RECORD |
| 34 | RECORD | ask the new file | RECORDING |
| 40 | RECORDING | wait for the end; every 5 s go and look | CHECK, CLOSE |
| 45 | CHECK | ask whether the file is still written | STOP_BEFORE, RECORDING |
| 50 | CLOSE | close the file | IDLE |

No retry in `ERROR`: a recorder that is not there is looked for every 5 s from `FAILURE`, and the offers go on without it.

What is to be recorded, `recording_wanted` of the rules, that the recorder reads:

| Recording asked | Session open and `record_sessions` | `record_reservations` | Recorded |
|---|---|---|---|
| yes | any | any | yes |
| no | yes | any | yes |
| no | no | true | while somebody has the robot, or waits for it and is not passed over |
| no | no | false | no |

`recording_asked` is an input set by the service `record`, kept in the state file. A session that opens or closes while a recording was asked changes nothing of it: the file goes on, and `record` ends it. With nothing to be recorded, a recorder that is not there does not hold the offers.

### `Channels`

| Number | State | Work | May go to |
|---|---|---|---|
| 10 | SETUP | open the topics and the services of the robot, and the channels of who has the robot or waits | IDLE |
| 20 | IDLE | pass on or refuse, see who acts from below | SERVICE_UNDER_WAY |
| 30 | SERVICE_UNDER_WAY | as IDLE, with a service passed on that has no answer yet: no offer | WAIT_FOR_NEWS |
| 40 | WAIT_FOR_NEWS | as IDLE, until the topics that tell `busy` have spoken after the service: no offer | IDLE, SERVICE_UNDER_WAY |

## Several robots

The launch file takes several namespaces and starts a node for each. The nodes share nothing: each robot has its holder, its queue, its session, its state file and its recording. `timeline` reads several recordings together.

An agent that needs two robots reserves them one after the other. Two agents that do it in opposite order may wait for each other until a declared time ends: ask for them always in the same order, for example by name.

Checked by `test/test_machine.py`: the tables of this file against `states.py`, and rule 2.

Checked against: the ROS 2 developer guide and code style (living, read for Jazzy and Lyrical) and the tables of `states.py`, 2026-12-24; the tables by `test/test_machine.py`. Deviations: the four differences from the rules of construction are listed above, each with its reason.
