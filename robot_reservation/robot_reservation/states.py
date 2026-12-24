# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""
States of every machine of the package, and the transitions each may make.

The numbers are 10 apart, so that a state can be inserted between two. INIT,
SETUP, IDLE, FAILURE and ERROR are the same for every machine; the transitions
to ERROR, and those out of INIT, ERROR and FAILURE, are written once, in
`machine.py`. The tables of DESIGN.md are checked against this file.
"""

INIT = 0
SETUP = 10
IDLE = 20
FAILURE = 10000
ERROR = 99999

COMMON_NAMES = {INIT: 'INIT', SETUP: 'SETUP', IDLE: 'IDLE', FAILURE: 'FAILURE', ERROR: 'ERROR'}

# ---- the reservation of one robot (rules.py) -------------------------------------------
OFFERED = 30
ACTIVE = 40
SUSPENDED = 50
WAIT_FOR_RESUME = 55

RESERVATION_NAMES = {
    **COMMON_NAMES,
    OFFERED: 'OFFERED',
    ACTIVE: 'ACTIVE',
    SUSPENDED: 'SUSPENDED',
    WAIT_FOR_RESUME: 'WAIT_FOR_RESUME',
}
RESERVATION_TRANSITIONS: dict[int, tuple[int, ...]] = {
    SETUP: (IDLE, OFFERED, ACTIVE, SUSPENDED, WAIT_FOR_RESUME),
    IDLE: (OFFERED,),
    OFFERED: (IDLE, ACTIVE),
    ACTIVE: (IDLE, SUSPENDED),
    SUSPENDED: (IDLE, WAIT_FOR_RESUME),
    WAIT_FOR_RESUME: (IDLE, ACTIVE, SUSPENDED),
}

# ---- the recorder (recorder.py) --------------------------------------------------------
WAIT_FOR_RECORDER = 15
STOP_BEFORE = 30
RESUME = 32
RECORD = 34
RECORDING = 40
CHECK = 45
CLOSE = 50

RECORDER_NAMES = {
    **COMMON_NAMES,
    WAIT_FOR_RECORDER: 'WAIT_FOR_RECORDER',
    STOP_BEFORE: 'STOP_BEFORE',
    RESUME: 'RESUME',
    RECORD: 'RECORD',
    RECORDING: 'RECORDING',
    CHECK: 'CHECK',
    CLOSE: 'CLOSE',
}
RECORDER_TRANSITIONS: dict[int, tuple[int, ...]] = {
    SETUP: (IDLE, WAIT_FOR_RECORDER),
    WAIT_FOR_RECORDER: (IDLE, STOP_BEFORE, RECORDING),
    IDLE: (WAIT_FOR_RECORDER, STOP_BEFORE),
    STOP_BEFORE: (IDLE, RESUME),
    RESUME: (RECORD,),
    RECORD: (RECORDING,),
    RECORDING: (CHECK, CLOSE),
    CHECK: (STOP_BEFORE, RECORDING),
    CLOSE: (IDLE,),
}

# ---- the commands of the robot (channels.py) -------------------------------------------
SERVICE_UNDER_WAY = 30
WAIT_FOR_NEWS = 40

CHANNELS_NAMES = {
    **COMMON_NAMES,
    SERVICE_UNDER_WAY: 'SERVICE_UNDER_WAY',
    WAIT_FOR_NEWS: 'WAIT_FOR_NEWS',
}
CHANNELS_TRANSITIONS: dict[int, tuple[int, ...]] = {
    SETUP: (IDLE,),
    IDLE: (SERVICE_UNDER_WAY,),
    SERVICE_UNDER_WAY: (WAIT_FOR_NEWS,),
    WAIT_FOR_NEWS: (IDLE, SERVICE_UNDER_WAY),
}
