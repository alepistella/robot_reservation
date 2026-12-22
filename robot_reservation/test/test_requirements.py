# SPDX-FileCopyrightText: 2026 Alessandro Pistella
# SPDX-License-Identifier: Apache-2.0
"""Every requirement has a test that names it, and every test names a requirement."""

import ast
from pathlib import Path
import re

import pytest

PACKAGE = Path(__file__).parents[1]


def named() -> dict[str, set[str]]:
    """Return the requirements that each test names."""
    found = {}
    for path in sorted(PACKAGE.glob('test/test_*.py')):
        for part in ast.parse(path.read_text()).body:
            if isinstance(part, ast.FunctionDef) and part.name.startswith('test_'):
                marks = ' '.join(ast.unparse(mark) for mark in part.decorator_list)
                found['%s::%s' % (path.name, part.name)] = set(re.findall(r'RES-\d{3}', marks))
    return found


@pytest.mark.req('RES-061')
def test_requirements_and_tests() -> None:
    """The two lists cover each other."""
    written = re.findall(r'^\| (RES-\d{3}) \|', (PACKAGE / 'REQUIREMENTS.md').read_text(), re.M)
    assert len(set(written)) == len(written)
    tests = named()
    assert [name for name, ids in tests.items() if not ids] == []
    assert set().union(*tests.values()) == set(written)
