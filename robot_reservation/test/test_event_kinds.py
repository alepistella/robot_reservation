# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""The kinds of the events in the code against the constants of the message."""

from pathlib import Path
import re

import pytest

from robot_reservation_interfaces.msg import ReservationEvent

CODE = Path(__file__).resolve().parents[1] / 'robot_reservation'


@pytest.mark.req('RES-050')
def test_every_kind_is_a_constant_of_the_message() -> None:
    """A kind that the code tells and the message does not list is a mistake."""
    # not the names of the states: states.ACTIVE, and STATUS that tells FREE
    told = set(re.findall(r"'([A-Z_]{3,})'", (CODE / 'rules.py').read_text())) - {'ACTIVE', 'FREE'}
    assert {'ASKED', 'SESSION_CLOSED', 'RECORDING_ASKED'} <= told
    assert not [kind for kind in sorted(told) if getattr(ReservationEvent, kind, '') != kind]
