from __future__ import annotations

import pytest

from leanc.rules.library_macros import library_macros

LIBRARY = """\
# 1 "/usr/include/types.h" 1 3
#define CHAR_LIMIT BYTE_LIMIT
#define CLAMP(low, value) ((value) < (low) ? FLOOR : (value))
#define WIDE(c) (c ## UL)
#define HEXED(c) 0x ## c
#define NAMED(c) BASE_ ## c
#define NAME "QUOTED" 'Q' 10UL
#define EMPTY
# 1 "own.h" 1
#define SIZE OWN_LIMIT
"""


def _library():
    return library_macros(LIBRARY, lambda name: None if name.startswith("/") else name)


@pytest.mark.parametrize("macro", ["BYTE_LIMIT", "FLOOR"])
def test_a_name_in_a_macro_of_the_library_is_read(macro):
    assert _library().reads(macro, set(), project_pastes=False)


@pytest.mark.parametrize("macro", ["CHAR_LIMIT", "low", "value", "c", "QUOTED", "Q", "UL", "OWN_LIMIT", "SIZE", "EMPTY"])
def test_a_name_no_macro_of_the_library_expands_is_not(macro):
    assert not _library().reads(macro, set(), project_pastes=True)


@pytest.mark.parametrize(
    ("macro", "spelled", "project_pastes", "read"),
    [
        ("W_UL", {"WIDE", "W_"}, False, True),
        ("UL", {"WIDE"}, False, True),
        ("BASE_W", {"NAMED", "W"}, False, True),
        ("W_UL", {"WIDE", "W"}, True, True),
        ("W_UL", {"WIDE", "W"}, False, False),
        ("W_UL", {"W_"}, True, False),
        ("W_L", {"WIDE", "W_"}, True, False),
    ],
)
def test_a_name_a_macro_of_the_library_can_paste_is_read(macro, spelled, project_pastes, read):
    assert _library().reads(macro, spelled, project_pastes) is read
