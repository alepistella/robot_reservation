^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Changelog for package robot_reservation
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Forthcoming
-----------
* Fix: a holder was suspended by its own stop. When the node read the stop of the robot for the first time just after the holder had asked a command that may stop the robot, it forgot that request, took the stop that followed as set by somebody else and suspended the holder, who could not release it. The request is now forgotten only when a stop that was set is released. Test ``test_own_stop_asked_before_the_stop_is_first_read``

0.1.0 (2026-12-22)
------------------
* Node ``reservation_node``, commands ``reservation`` and ``timeline``, launch file with the gateway of the agents, demo on turtlesim in three stories
* Several robots: a reservation and a queue for each, one gateway
* Design with every state and transition, requirements named by the tests
