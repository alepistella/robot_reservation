---
name: robot-reservation
description: Reserve a ROS 2 robot through robot_reservation before commanding it, keep the reservation while working and give the robot back. Use it whenever an agent has to move or command a robot that runs the reservation node.
---

# Reserve the robot before you command it

A robot that runs `robot_reservation` gives control to one agent at a time. Your commands pass only while the robot is yours. This page is the whole procedure, from the request to the release.

## Before the first command

The command `reservation` needs Python, git to install it and, on Ubuntu, the package `python3-venv`; no ROS 2:

```bash
python3 -m venv ~/reservation && . ~/reservation/bin/activate
pip install "robot_reservation[command] @ git+https://github.com/alepistella/robot_reservation#subdirectory=robot_reservation"
export RESERVATION_HOST=<computer of the gateway> RESERVATION_AS=<your name>
```

`RESERVATION_PORT` (9091 unless told) and `RESERVATION_NAMESPACE` (the robot, when there are several) are given in the same way. In a new shell activate the environment again. Take one name and keep it for the whole work: it is written in the recording beside each of your commands.

## The procedure

1. Look: `reservation status --events 20` tells who has the robot, who waits and the last facts. Reading the robot needs no reservation: subscribe to its topics as they are. A wrong message type gives silence and no error, so ask the type of a topic first.
2. Ask: `reservation reserve --for 10m --why "<what you will do>" --moves`. Declare the time you need and leave `--moves` out if the robot stays still. The command ends when the robot is yours, and your time begins then, not while you wait. A request that moves the robot is offered only while the owner has a session open: when the command says that motion waits for the session, leave it waiting in the background and tell the owner, who opens it with `reservation session open "<words>"`; where the robot is configured with `offer_before_session` it is offered in its turn, and you open the session with the same order after you have the robot.
3. Command the robot on your channel: the names of its commands under your name, for example `reservation/<your name>/cmd_vel` in place of `cmd_vel`. A robot with a namespace has it in front: `/<namespace>/reservation/<your name>/cmd_vel`. With ROS 2: `ros2 topic pub -r 10 -t 50 -w 1 /reservation/<your name>/cmd_vel geometry_msgs/msg/Twist '{linear: {x: 0.2}}'`. Without, see the example below. Commands sent anywhere else are refused.
4. Start `reservation watch` in the background. It ends at the first news that needs you, and prints the words to start it again with `--after`. After the release it ends by itself.
5. Write what you do: `reservation note STEP "run 2 of 5"`, and `RESULT` or `ANOMALY` when there is one.
6. Stop the robot, with a zero velocity on your channel, before you release it: the node passes commands and sends none of its own, so a robot that keeps its last command goes on. Then give it back as soon as you have finished, with the outcome: `reservation release "5 runs, all good"`.

Without ROS 2, the library `roslibpy` that comes with the command speaks to the gateway:

```python
import os
import time

import roslibpy

robot = roslibpy.Ros(os.environ['RESERVATION_HOST'], 9091)
robot.run(5)
name = '/reservation/%s/cmd_vel' % os.environ['RESERVATION_AS']
channel = roslibpy.Topic(robot, name, 'geometry_msgs/msg/Twist')
channel.advertise()
time.sleep(1.0)  # the gateway needs a moment to open the topic
for _ in range(50):
    channel.publish(roslibpy.Message({'linear': {'x': 0.2}}))
    time.sleep(0.1)
channel.publish(roslibpy.Message({}))  # zero velocity: the robot stops
time.sleep(0.5)
robot.terminate()
```

When the work is one program, `reservation run --for 10m --why "<what>" --moves -- <program>` does steps 2 and 6: it waits, runs the program with the robot and gives it back at once when the program ends. The program extends with `reservation extend --for 5m`; when the time ends first, it is ended. What it left in the background is ended too, but not what runs on another computer through `ssh`, in a container of `docker run -d` or in a session of its own (`setsid`): the program ends those itself. `run` prints the news of your reservation in its own output, so `watch` is not needed with it; the notes are still yours to write, from the program or beside it.

## What the news asks of you

| News | What you do |
|---|---|
| the time is nearly over | `reservation extend --for 5m`, or finish and release |
| nothing from you for a while and somebody waits | release if you have finished; if you still work, write a note of what you are doing (`reservation note STEP "<what>"`), which also tells the one that waits. If your work is long and silent, such as a count or a measurement with the robot still, write that note at its start |
| somebody asks the release | `reservation answer "<yes, or when>"`. You keep your declared time if you need it |
| suspended | something nearer to the robot acted: its stop, its gamepad, a safety program. Stop sending commands and wait. When the news says it has ended, look at the robot's state and then `reservation resume` |
| the reservation has ended | stop. Ask again if you need more |

## Rules

- Never command the robot without a reservation, and never by a way that goes around the node.
- The stop of the robot is free for everybody: on your channel it passes also when the robot is not yours. Your channel is there from your first request. A name that never asked has no channel: it calls the stop service of the robot itself, which the gateway of the agents shows when the launch file names it in `free_services`.
- A stop that you asked while the robot was yours is yours to release on your channel. Any other stop, also one that you asked before you took the robot, is not: it is released on the robot itself, or by you after the owner allows it with `reservation allow-stop-release`.
- Who opened the session closes it. The session and the end of the reservation of another name are orders of the owner of the robot. Do not open or close the session unless the owner has told you that you may, and then open it before you reserve and close it while the robot is still yours, in place of the release: the close ends a reservation that moves the robot and the file with it, so the recording of the session is one file and the next name in the queue cannot take the robot inside your session. If your reservation keeps the robot still, release it after the close.
- The service `record` is for a person who wants a recording with no reservation. Where the sessions are recorded do not call it: a recording that somebody asked would end. What you do is recorded with the session, or with your reservation when the robot is so configured. Where the owner has left the sessions out of the recordings (`record_sessions` false), who needs a recording asks it with `record` (`ros2 service call /reservation/record std_srvs/srv/SetBool "{data: true}"`, or the same call through rosbridge) and ends it when the measure is over; nobody ends the one of another.
- After a restart of the robot that cut a recording asked with `record`, nothing starts again by itself: the timeline says so. Ask it again if you still need it.
- If the robot is of another agent, wait for your turn or ask with `reservation ask-release "<why>"`. Do not ask again and again.
- For two robots, reserve them one after the other, always in the same order.

`reservation report` tells how long each name asked, used and waited for the robot, and how long nobody had it. Use it to declare a time near to what you need.

## Exit status

0 done, 1 refused, 2 wrong words, 3 the robot is not there, 4 the command itself does not work. `run` has the one of its program, and 124 when the reservation ended first. On 1 read the cause that is printed and do not try again with no change. On 3 tell the owner.
