# ![Robot Reservation: one ROS 2 robot, many agents, one in control at a time](docs/images/title.png)

[![ci](https://github.com/alepistella/robot_reservation/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/alepistella/robot_reservation/actions/workflows/ci.yml)
[![ROS 2 Jazzy](https://img.shields.io/badge/ROS%202-Jazzy-22314E?logo=ros)](https://docs.ros.org/en/jazzy/)
[![ROS 2 Lyrical](https://img.shields.io/badge/ROS%202-Lyrical-22314E?logo=ros)](https://docs.ros.org/en/lyrical/)
[![Python 3.12 and 3.14](https://img.shields.io/badge/Python-3.12%20%7C%203.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Coverage above 90%](https://img.shields.io/badge/coverage-above%2090%25-4c9a2a)](tools/check.sh)
[![Quality Level 4 of REP 2004](https://img.shields.io/badge/REP%202004-Quality%20Level%204-8a6d3b)](robot_reservation/QUALITY_DECLARATION.md)
[![Licence Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)

![Animation, two runs side by side at the same moment. On the left three agents publish on cmd_vel together, the robot draws a scribble and the recording does not tell who sent what. On the right the node robot_reservation stands between the agents and the robot: it takes the requests, tells each agent its place in the queue, passes the commands of the holder and stops those of the others, and the robot draws a square, a circle and a zigzag, each command with its sender.](docs/images/demo.gif)

Three AI agents work in parallel on the same robot. Each has something to test, and ROS 2 lets all of them publish on `cmd_vel` at the same moment. The robot obeys whichever message came last, every test fails, and the recording does not say who sent what.

`robot_reservation` gives the robot to one of them at a time:

- **Exclusive control.** An agent asks for the robot and says what for and for how long. Its commands pass; those of the others are refused, with the reason.
- **A queue.** First come, first served. Each one is called when its turn comes.
- **A declared time.** Every request says how long it needs. Who waits can ask for an early release, and the time ends by itself if an agent dies.
- **Who did what, and when.** Requests, commands, refusals and notes are ROS 2 topics, so they land in the rosbag beside the sensor data, on the same clock. One command prints the timeline.
- **The robot comes first.** Its stop, its gamepad and its safety programs do not go through the reservation and are never blocked. When one of them acts, the holder is suspended.
- **One robot or several.** Each robot has a reservation and a queue of its own.

It works with people and scripts as it does with AI agents.

## Try it in two minutes, without a robot

With Docker:

```bash
git clone https://github.com/alepistella/robot_reservation
cd robot_reservation
docker build -t robot_reservation .
docker run --rm robot_reservation
```

Three agents ask for the same turtle of turtlesim, wait their turns and draw. Then the timeline is read back from the recording:

```text
15:26:14.626  ASKED          alfa       draw a figure; 30 s; moves
15:26:14.636  ASKED          beta       draw a figure; 30 s; moves
15:26:14.638  SESSION_OPENED -          go, I am here
15:26:14.639  ASKED          gamma      draw a figure; 30 s; moves
15:26:15.223  RECORDER       -          recording /tmp/r/20261222_152614
15:26:15.324  OFFERED        alfa       to take in 5 s
15:26:15.647  SENT           beta       cmd_vel: 2 messages in 0.1 s
15:26:15.648  REFUSED        beta       cmd_vel not passed: the robot is reserved by alfa
...
15:26:28.313  RELEASED       beta       figure drawn
15:26:28.320  OFFERED        gamma      to take in 5 s
15:26:28.466  TAKEN          gamma      for 30 s
15:26:28.487  CALLED         gamma      set_pen
15:26:28.504  CALLED         gamma      teleport_absolute
15:26:28.520  CALLED         gamma      set_pen
15:26:28.521  SENT           gamma      cmd_vel: 148 messages in 7.4 s
15:26:35.947  RELEASED       gamma      figure drawn
15:26:39.705  SESSION_CLOSED -          done, thank you
```

Two more stories are explained below. They run the same way:

```bash
docker run --rm robot_reservation tools/demo.sh time     # one forgets to release, one stops working
docker run --rm robot_reservation tools/demo.sh guard    # a program of the robot acts from below
```

With ROS 2 on your computer you see the turtle draw. The first launch is with no reservation, the second with it:

```bash
mkdir -p ~/ws/src && cd ~/ws/src
git clone https://github.com/alepistella/robot_reservation
cd ~/ws && rosdep install --from-paths src --ignore-src -y && colcon build
source install/setup.bash
ros2 launch robot_reservation demo.launch.py reservation:=false
ros2 launch robot_reservation demo.launch.py
```

Add `story:=time` or `story:=guard` for the other two.

## How it works

![Diagram. Agent alfa and agent beta each send their commands on their own channel, reservation/alfa/cmd_vel and reservation/beta/cmd_vel, to the reservation node. The node passes to the robot only the cmd_vel of the holder. The programs of the robot, its gamepad and its stop act on the robot directly, and when one of them acts the node suspends the holder. The data of the robot go to everybody.](docs/images/how_it_works.svg)

Each agent has a channel: the commands of the robot under its own name. The node passes on the channel of the holder and refuses the others. The name in the topic is what makes the recording readable: `reservation/alfa/cmd_vel` was sent by alfa.

Everybody reads the robot at any time, with no reservation.

| Step | What happens |
|---|---|
| request | name, purpose, declared time, and whether the robot will move |
| offer | when the turn comes. It is taken within `offer_time`, or it goes to the next |
| in use | the commands of the holder pass |
| warning | `warning_time` before the end. `extend` gives more, up to `maximum_time` |
| silence | with nothing from the holder for `idle_time` while somebody waits, the holder is told once. Nothing is taken from it |
| release asked | one in the queue asks, the holder answers. Silence does not cut the declared time |
| end | `release`, with the outcome in words, or the end of the time |

A request that moves the robot is offered only while a session is open. The owner opens it when the robot may move, and closes it at the end. Where the agents open the session themselves, the parameter `offer_before_session` keeps the place of such a request in the queue: it is offered in its turn, and nothing moves until the session is open.

## Every request declares its time

![Animation. Alfa declares 20 seconds, draws its circle and forgets to release. Beta, next in the queue, asks for the release through the node; alfa answers and releases. Beta declares 12 seconds, draws its square and stops working: the node warns it, ends its time and gives the robot to gamma.](docs/images/time.gif)

The time is part of the request, and everybody in the queue sees it. Three things can happen before it is over:

- the holder finishes early and releases: the next one goes at once;
- the holder forgets: the first who needs the robot asks with `ask_release`, the holder is told, and answers or releases;
- the holder is gone: it is warned, its time ends, and the robot goes to the next one with nobody's help.

## The robot keeps its own safety

![Animation. Alfa drives towards a wall. A program that runs on the robot, the wall guard, sends its commands directly to the robot, around the node, and backs it off. Meanwhile the node suspends alfa and stops its commands. When the guard has finished, alfa says resume and drives away.](docs/images/guard.gif)

The node stands between the agents and the robot, not between the robot and itself. The limits of the firmware, the stop, the gamepad and any safety program send their commands directly, as they did before, and nothing here can block them. The node sees that somebody acts from below, suspends the holder and writes it in the timeline. The holder goes on with `resume`, after the other has finished.

## Put your robot in it

List the commands of your robot, topics and services, in a file of parameters. [turtlesim.yaml](robot_reservation/config/turtlesim.yaml) is the one of the demo. For a robot with an emergency stop:

```yaml
/**/reservation:
  ros__parameters:
    topics:
      - geometry_msgs/msg/Twist cmd_vel moves
    services:
      - std_srvs/srv/Trigger emergency/request stop
      - std_srvs/srv/Trigger emergency/release stop_release
    watches:
      - stop std_msgs/msg/Bool emergency data true stop latched
```

Start the recorder of ROS 2 in one terminal and the reservation in another:

```bash
ros2 bag record --all-topics --start-paused -o ~/bags/idle_$(date +%s)
```

```bash
ros2 launch robot_reservation reservation.launch.py config:=my_robot.yaml \
    recorder:=/rosbag2_recorder recording_directory:=$HOME/bags state_file:=$HOME/reservations.json
```

The node starts and stops the recorder of ROS 2: one file for each session, which goes on until the release when somebody still has the robot at the close. After a restart the holder and the queue go on, and so does a recording that is still being written. The parameters are in the [README of the package](robot_reservation/README.md).

### Several robots

```bash
ros2 launch robot_reservation reservation.launch.py config:=my_robot.yaml namespace:="rover1 rover2"
```

Each robot has its own node, queue, session and timeline, and the agents reach all of them through one gateway: `reservation reserve --robot rover1`. With several robots, each has a recorder in its namespace that writes its own topics:

```bash
ros2 run rosbag2_transport recorder --ros-args -r __ns:=/rover1 -r __node:=rosbag2_recorder \
    -p record.regex:="/rover1/.*" -p record.start_paused:=true -p storage.uri:=$HOME/bags/idle_rover1
```

The launch file then takes `recorder:=rosbag2_recorder`, with no slash before it. An agent that needs two robots together reserves them one after the other, everybody in the same order, so that two agents never wait for each other.

## Let an agent use it

An agent on another computer needs Python and no ROS 2. The launch file opens a rosbridge gateway, port 9091, that shows the readings, the reservation and the channels, and no direct command or action of the robot. An agent that reaches ROS through rosbridge, by an MCP server or a script, sends its commands on the names of its channel.

```bash
pip install './robot_reservation[command]'
export RESERVATION_HOST=robot.local RESERVATION_AS=alfa
reservation reserve --for 10m --why "straight at 0.2 m/s on the carpet" --moves
reservation note STEP "run 2 of 5"
reservation release "5 runs, all good"
```

In one line, with a program that does the work: `reservation run --for 10m --why "straight at 0.2 m/s" --moves -- ./trial.sh`. The robot is given back as soon as the program ends.

`reservation reserve` ends when the robot is yours, and `reservation watch` ends at the first news that needs you: release asked, time nearly over, suspension. Left in the background, their end wakes the agent.

### The skill for the agents

An agent does not know by itself that the robot is shared. [skills/robot-reservation/SKILL.md](skills/robot-reservation/SKILL.md) tells it: look who has the robot, ask it with the time and the purpose, command it only on its own channel, watch the news, write what it does, give the robot back. It also tells what to do when the time is nearly over, when somebody asks the release and when the agent is suspended, and what is never done: a command without a reservation, the release of a stop it did not ask for.

To use it:

1. Install the command where the agent works: `pip install './robot_reservation[command]'`.
2. Give the agent its name and the computer of the gateway: `RESERVATION_AS` and `RESERVATION_HOST`.
3. Give the agent the skill. Where the agent loads skills from a folder, copy `skills/robot-reservation/` there. Otherwise put the text of `SKILL.md` in its instructions.

From then on the agent reserves the robot before each work, with no more words from you. The file is plain Markdown: add below it what is of your robot, for example the names of its commands and its limits.

## Which node sent that command?

![Animation. The timeline read from the recording: a bar for each agent with when it waited, was refused and drove, and below the lines printed by the command.](docs/images/timeline.gif)

A `Twist` has no sender, and a rosbag of `cmd_vel` alone cannot tell. With the reservation the answer is in the recording:

```bash
ros2 run robot_reservation timeline <recording>
ros2 run robot_reservation timeline <recording> --who alfa
```

Several recordings, of several robots too, make one timeline. The events are the topic `reservation/events`, so the same timeline is there for your own scripts and for the viewers that open a rosbag.

## What else exists

| Package | What it gives |
|---|---|
| [twist_mux](https://github.com/ros-teleop/twist_mux) | the velocity with the highest priority passes, with locks |
| [Spot lease](https://dev.bostondynamics.com/docs/concepts/lease_service) | one owner of the body at a time |
| [Open-RMF](https://github.com/open-rmf/rmf_ros2) | tasks and shared places for a fleet |
| [robot_reservation](https://github.com/alepistella/robot_reservation) | one holder at a time, queue, declared time, topics and services, timeline in the recording |

twist_mux and this package work together: the reservation takes the place of one of its inputs.

## Limits

It is for agents that cooperate. It carries no authentication, and who reaches `cmd_vel` directly can still command the robot: the node sees it, writes it in the timeline and suspends the holder. It is no safety function: the stop of your robot stays its own.

## Videos

The animations of this page, and three more, are in [docs/videos](docs/videos/README.md) at full size, wide and portrait.

## Quality

More than 200 tests, coverage by lines and branches held above 90%, types checked, ROS 2 style, shell scripts by ShellCheck, licence and author of every file by REUSE 3.3: `tools/check.sh` runs all of it in the image above, and the continuous integration on every change. The node is made of three state machines: the [design](robot_reservation/DESIGN.md) has every state and transition, and every [requirement](robot_reservation/REQUIREMENTS.md) names the tests that check it. Quality Level 4 of REP 2004: [declaration](robot_reservation/QUALITY_DECLARATION.md).

It was born for [Blackjack Rover](https://github.com/alepistella/blackjack). If you try it on your robot, [open an issue](https://github.com/alepistella/robot_reservation/issues) with your configuration: I would like to collect them here.
