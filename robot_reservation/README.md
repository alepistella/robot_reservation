# robot_reservation

The node, the commands and the demo of the reservation of a robot. What it is for, how to try it and how to put a robot in it: [README of the repository](../README.md).

| Executable | What it does |
|---|---|
| `reservation_node` | the service |
| `reservation` | the reservation from a computer without ROS 2, through rosbridge |
| `timeline` | prints who did what and when from a recording |
| `demo_agent` | the agents of the demo, its owner, and the program of the robot that acts from below |

One node serves one robot. The launch file starts one for each name in `namespace`, with a queue, a state file and a recording directory of its own.

How it is built: [DESIGN.md](DESIGN.md). What it must do, and the tests that check it: [REQUIREMENTS.md](REQUIREMENTS.md).

## Who stands above

The nearer to the robot, the more important. The programs that run on the robot, its gamepad, its page and its stop do not go through this node and are never held by it. When one of them acts, the node sees it and suspends the holder: its commands wait until nobody acts any more and the holder says `resume`. A stop that the holder did not ask, set from below or asked by another agent or with the robot free, is not released on a channel: it is released on the robot itself, or by the holder after the owner allows it with `reservation allow-stop-release`. The refusal says so.

This is a tool for agents that cooperate. It is no protection against somebody who does not want to: who reaches the robot by another way can command it.

## The command `reservation`

It runs on a computer without ROS 2 and needs the Python package `roslibpy`, which the installation with `[command]` brings: see the [README of the repository](../README.md#let-an-agent-use-it). Without it `ros2 run robot_reservation reservation` tells the order that installs it.

```bash
reservation session open "go"
reservation reserve --as alfa --for 10m --why "straight at 0.2 m/s on the carpet" --moves
reservation watch --as alfa
reservation status --events 20
reservation run --as alfa --for 10m --why "straight at 0.2 m/s on the carpet" --moves -- ./trial.sh 0.2
reservation report
```

`run` waits for the robot, starts the program and gives the robot back as soon as the program ends, with its exit status as the outcome. The program finds the robot and the name in its environment, so `reservation extend --for 5m` works inside it. When the reservation ends first, or `run` is stopped, the program is ended: asked with SIGTERM, by force after 10 s. At every end, what the program left in the background is ended in the same way, before the robot is given back. A session of its own (`setsid`), a program started on another computer through `ssh` and a container of `docker run -d` are not part of it and are not ended. A program that closes its own session as its last step is left to its end. A suspension does not end the program: its commands are refused until `resume`. The exit status is the one of the program, 128 and the number of the signal that ended it, or 124 when the reservation ended first.

`report` tells from the events that the node keeps, the last 1000 since its start, how long each name asked, used and waited for the robot, and how long nobody had it.

`watch` prints the news and the words to wait for the next one, with `--after` and the number of the last event read. A suspended holder is told when what stood above has ended, and goes on with `resume`. Exit status: 0 done, 1 refused, 2 wrong words, 3 robot not there, 4 the command itself does not work. `--robot` is another name of `--namespace`. `--host`, `--port`, `--namespace` and `--as` can be given in `RESERVATION_HOST`, `RESERVATION_PORT`, `RESERVATION_NAMESPACE` and `RESERVATION_AS`.

## The recording

The node calls the services of the rosbag2 recorder: a file starts with the session, or with a reservation outside a session, and ends with it. While it records it asks the recorder every 5 s whether it still writes; if not, the timeline says so and a new file is started. A file has the date and time of its start as its name. A recorder in pause, as after a start with `--start-paused`, receives every topic of the robot and throws it away: with nothing to record the node stops it, and it receives none until the next file. The recorder named in `recorder` is for the node alone: a file that somebody else has put in pause is closed when the node starts again, and `resume` then writes nothing. A recorder that was killed and started again within a few seconds is not noticed, and receives every topic until the end of the next recording.

The service `record` starts a file for who only wants to record: it takes no reservation, nobody waits for it, and it goes on until `record` ends it, also across a session, or a restart of the node while the recorder still writes. When the restart has cut the file, as after the power went, nothing starts by itself: the timeline says so, and who wants it asks it again, also before the recorder is back: the file starts when it is. The request has no name: whoever calls `record` can end the recording that another asked. The timeline tells the start and the end that were asked.

```bash
ros2 service call /reservation/record std_srvs/srv/SetBool "{data: true}"
```

With the parameters as they come, nothing that an agent does is left out of the recording: the file goes on as long as the session is open or somebody has the robot. Closing the session ends the reservation of a holder that moves the robot, and the file with it. A holder that keeps the robot still goes on after the close, and the file goes on with it until its release. Who wants one file for one session opens the session while the robot is free and closes it while it still has the robot: after a release with the session open, the next in the queue takes the robot in the same file.

Start the recorder with the environment of this workspace sourced. A recorder that does not know the types of `robot_reservation_interfaces` leaves `reservation/state` and `reservation/events` out of the file and reports no error: the commands are recorded, the timeline is not.

The state file keeps the holder, the queue, the session and the recording across a restart of the node. Without it the numbers start again from 1. The timeline published before a restart is in the recording and no longer on the topic.

The timeline is latched, so rosbag2 writes in each new file also the facts of before. The command `timeline` leaves out those of the recordings before, and writes once what two recordings both have. With several robots each recorder writes only the topics of its robot, or the same commands are counted by two of them.

## Interfaces

Topics and services are in the namespace of the node, `reservation/`. Definitions in `robot_reservation_interfaces`.

| Name | Type | Content |
|---|---|---|
| `state` | `ReservationState` | holder, queue, session, recording, what stands above; latched |
| `events` | `ReservationEvent` | the timeline; latched, the last 1000 |
| `request` | `RequestReservation` | ask the robot |
| `take`, `release`, `ask_release`, `answer`, `resume` | `ReservationCommand` | acts of the agents, with the number of the reservation and a text |
| `end`, `allow_stop_release` | `ReservationCommand` | acts of the owner, with the words |
| `extend`, `note`, `session` | `ExtendReservation`, `AddNote`, `SetSession` | more time, a line of the timeline, the session of the owner |
| `record` | `std_srvs/SetBool` | start and end of a recording that needs no reservation; refused when something is recorded already, or with no recorder |
| `get_events` | `GetEvents` | the timeline after an event, for who was not listening |
| `<name>/<command>` | as the command | channel of each agent, opened at its first request |

## Parameters

| Name | Default | Meaning |
|---|---|---|
| `topics`, `services` | empty | commands of the robot, one for each line: `<type> <name> [flags]` |
| `watches` | empty | what tells that somebody acts from below: `<label> <type> <topic> <field> <value> <effect> [latched]` |
| `offer_time`, `warning_time`, `maximum_time` | 15.0, 60.0, 7200.0 s | see the life of a reservation |
| `idle_time` | 300.0 s | a holder with no command passed and no word at the desk for this long, while somebody waits, is told once; 0: never |
| `service_timeout` | 10.0 s | longest wait for a service of the robot |
| `writer_timeout` | 0.5 s | a command of others older than this has ended |
| `state_file` | empty | file for a restart; empty: nothing is kept |
| `recorder`, `recording_directory` | empty | node of rosbag2 to start and stop, and where it writes |
| `record_sessions` | true | record a session from its start to its end; false: a session alone starts no file |
| `record_reservations` | true | record also a reservation, with `record_sessions` false in a session too; with both false only what `record` asks is recorded |
| `offer_before_session` | false | true, for a robot where the holder opens the session itself: a request that moves keeps its place in the queue with no session open, and its commands that move pass only from the opening |

Flags of a command: `moves`, refused to a reservation that did not declare motion; `stop`, the request of the stop, which passes for everybody at any moment; `stop_release`, its release; `may_stop`, a command after which the robot may set its own stop, that is then a stop of the holder. Effects of a watch: `suspend`; `busy`, work still under way, holds the next offer, until the topic says otherwise or is silent for 3 s; `stop`, the state of the stop of the robot. A topic of commands is also watched for messages written by others. A name of a command is relative, with no slash before it. The node does not start with a line, a type or a field that is wrong, and says which.

A `suspend` that is latched lasts until its topic says otherwise: if the program that told it dies while it acts, nobody drives until it starts again. The topics are read with best effort, so that the commands of every publisher are seen.

[config/turtlesim.yaml](config/turtlesim.yaml) is an example to start from.

## Arguments of `reservation.launch.py`

| Name | Default | Meaning |
|---|---|---|
| `config` | required | file of the parameters above |
| `namespace` | empty | namespace of the robot; several, with spaces, for several robots |
| `state_file`, `recorder`, `recording_directory` | empty | as the parameters; with several robots, a file and a directory for each |
| `readings` | `odom joint_states imu/* scan battery_state` | topics that the agents may read through the gateway, with spaces |
| `free_services` | empty | services that the agents may call with no reservation, such as the request of the stop |
| `gateway` | true | start the rosbridge gateway of the agents |
| `port` | 9091 | its port |

## Quality

Quality Level 4 of REP 2004: [QUALITY_DECLARATION.md](QUALITY_DECLARATION.md). Licence: Apache-2.0.
