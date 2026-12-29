^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Changelog for package robot_reservation
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

0.3.1 (2026-12-29)
------------------
* ``colcon test`` runs the tests with pytest; before, it looked for them with unittest, found none and failed, as on the ROS build farm
* ``ros2bag`` and ``ros2launch`` are dependencies: the demo records with the first and is started with the second, and an installation from packages alone did not have them. ``ros2run`` is a dependency of the tests
* ``tools/farm.Dockerfile`` builds and tests the packages as the ROS build farm does, with only the declared dependencies; the continuous integration runs it on Jazzy and Lyrical

0.3.0 (2026-12-25)
------------------
* A recorder in pause with nothing to record is stopped: before, after its start and until the first file, it received every topic of the robot. On a robot with a camera that took 0.65 of a core
* The end of a reservation tells in the timeline the time used and the time asked
* Parameter ``offer_before_session``, false as before: when true, a request that moves the robot is not passed over in the queue while no session is open; its commands that move are refused until the holder opens one
* Parameter ``record_sessions``, true as before: when false, a session is not recorded for being open. With ``record_reservations`` false too, only what the service ``record`` asks is recorded
* A recording that ``record`` asked and that a restart has cut is not started again by itself; before, a new file began. Who asks it again before the recorder is back has its file when the recorder answers
* Service ``record`` is refused on a robot with no recorder; before, it was accepted and nothing was recorded
* A request that waits for the session is told the order that opens it, and the command ``reservation`` without ``roslibpy`` tells the order that installs it
* Order ``reservation run``: takes the robot, runs a program and gives the robot back when it ends; ends the program when the reservation ends before
* Order ``reservation report``: time asked, used and waited of each name, and the time in which the robot was free

0.2.0 (2026-12-24)
------------------
* Service ``record``: a recording on request, with no reservation; parameter ``record_reservations``. ``record`` is now a name of the node: an agent cannot have it
* The command ``reservation`` tells in 5 s that the robot is off; before, in 10 s
* The demo ends with an error when a service gives no answer in 10 s; before, it waited for ever
* A holder from which nothing has passed for ``idle_time`` (300 s; 0: never) while another request waits is told once for each silence, with the event ``WARNED``. Nothing is taken from it
* A recorder that does not work is told again when a recording is wanted again at once; before, only the first time was told

0.1.1 (2026-12-23)
------------------
* The maintainer has an address that receives mail
* Test ``test_no_offer_while_a_service_is_under_way`` waits for the event of the second offer: it failed now and then when the state arrived before it

0.1.0 (2026-12-22)
------------------
* Node ``reservation_node``, commands ``reservation`` and ``timeline``, launch file with the gateway of the agents, demo on turtlesim in three stories
* Several robots: a reservation and a queue for each, one gateway
* Design with every state and transition, requirements named by the tests
* Fix: a holder was suspended by its own stop. When the node read the stop of the robot for the first time just after the holder had asked a command that may stop the robot, it forgot that request, took the stop that followed as set by somebody else and suspended the holder, who could not release it. The request is now forgotten only when a stop that was set is released. Test ``test_own_stop_asked_before_the_stop_is_first_read``
* The refusal to release a stop that the holder did not ask now says who can release it and how: on the robot itself, or by the holder after ``reservation allow-stop-release`` of the owner. README and skill say the same
