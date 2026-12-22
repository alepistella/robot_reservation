# robot_reservation_interfaces

Messages and services of `robot_reservation`, the service that lets a group of agents, working in parallel, test the functions of one robot. No standard type exists for them.

| Message | Content |
|---|---|
| `Reservation` | who, what for, for how long, whether the robot moves |
| `ReservationState` | holder, queue, session, recording, what stands above |
| `ReservationEvent` | one line of the timeline |

| Service | Content |
|---|---|
| `RequestReservation` | ask the robot |
| `ReservationCommand` | one act on a reservation, by its number, with a text |
| `ExtendReservation` | more time |
| `GetEvents` | the events after one, for who was not listening |
| `AddNote` | a step, a result or an anomaly in the timeline |
| `SetSession` | open or close the session in which the robot may move |

The meaning of each field is in its definition. Quality Level 4 of REP 2004: [QUALITY_DECLARATION.md](QUALITY_DECLARATION.md). Licence: Apache-2.0.
