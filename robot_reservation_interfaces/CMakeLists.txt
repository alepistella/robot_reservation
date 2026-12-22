# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.8)
project(robot_reservation_interfaces)

find_package(ament_cmake REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/Reservation.msg"
  "msg/ReservationEvent.msg"
  "msg/ReservationState.msg"
  "srv/AddNote.srv"
  "srv/ExtendReservation.srv"
  "srv/GetEvents.srv"
  "srv/RequestReservation.srv"
  "srv/ReservationCommand.srv"
  "srv/SetSession.srv"
  DEPENDENCIES builtin_interfaces
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
