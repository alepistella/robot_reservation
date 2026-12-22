# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""File that keeps the reservations across a restart."""

import json
import os
from pathlib import Path
from typing import Any


def save(path: Path, content: dict[str, Any]) -> None:
    """Write the file whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + '.new')
    with draft.open('w', encoding='utf-8') as stream:
        json.dump(content, stream)
        stream.flush()
        os.fsync(stream.fileno())
    draft.replace(path)


def load(path: Path) -> dict[str, Any] | None:
    """Return what was saved, None when there is no file."""
    try:
        content = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    if not isinstance(content, dict):
        raise ValueError('%s does not hold a reservation' % path)
    return content
