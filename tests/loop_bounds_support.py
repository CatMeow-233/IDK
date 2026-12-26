from __future__ import annotations

import pytest

from leanc.backends.cbmc import loop_bounds
from leanc.backends.cbmc.gate_state import LOOP_BOUNDS_DETAIL, SEARCH_NOTE
from leanc.foundation.models import StageResult

LONG_ENOUGH_S = 1000.0


def search_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loop_bounds, "FIRST_LOOK_S", 0.0)
    monkeypatch.setattr(loop_bounds, "FREE_SEARCH_S", LONG_ENOUGH_S)


def never_search_beside_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loop_bounds, "FIRST_LOOK_S", LONG_ENOUGH_S)


def used_bounds(result: StageResult) -> dict[str, dict[str, int]]:
    return result.details[LOOP_BOUNDS_DETAIL]["used"]


def search_of(result: StageResult) -> dict:
    return result.details[LOOP_BOUNDS_DETAIL]["search"]


def rounds_of_the_search(result: StageResult) -> list[list[str]]:
    return [item.argv for item in result.invocations if item.note == SEARCH_NOTE]
