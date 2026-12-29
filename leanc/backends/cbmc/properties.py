from __future__ import annotations

import os
from collections.abc import Collection
from dataclasses import dataclass, field

from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.counterexample.locations import is_cprover_pseudo_file, location_from_cbmc
from leanc.backends.counterexample.properties import (
    HARNESS_ASSERTION_CLASS,
    is_unwinding_property,
    property_class,
)
from leanc.rules.inserted_checks import PROPERTY_CLASS_OF_INSERTED_CHECKS, REPORTED_FAILURE

HARNESS_ENTRY_POINT = "main"
CLAIMS_DETAIL = "claims_of_the_approved_files"
CLASSES_OF_CLAIMS = (HARNESS_ASSERTION_CLASS, PROPERTY_CLASS_OF_INSERTED_CHECKS[REPORTED_FAILURE])


@dataclass
class PropertyTally:
    violated: list[dict] = field(default_factory=list)
    unwinding_failed: list[dict] = field(default_factory=list)
    undecided: list[dict] = field(default_factory=list)
    checked: int = 0
    checked_in_the_program: int = 0
    holding: int = 0
    unwinding_total: int = 0


def _status(result: dict) -> str:
    return str(result.get("status", "")).upper()


def _tally_unwinding_assertion(tally: PropertyTally, result: dict) -> None:
    tally.unwinding_total += 1
    status = _status(result)
    if status == PROPERTY_VIOLATED:
        tally.unwinding_failed.append(result)
    elif status != PROPERTY_HOLDS:
        tally.undecided.append(result)


def _is_of_a_library_model(result: dict) -> bool:
    location = location_from_cbmc(result.get("sourceLocation"))
    return location is not None and location.file is not None and is_cprover_pseudo_file(location.file)


def _tally_real_property(tally: PropertyTally, result: dict) -> None:
    tally.checked += 1
    tally.checked_in_the_program += not _is_of_a_library_model(result)
    status = _status(result)
    if status == PROPERTY_VIOLATED:
        tally.violated.append(result)
    elif status == PROPERTY_HOLDS:
        tally.holding += 1
    else:
        tally.undecided.append(result)


def tally_properties(results: list[dict]) -> PropertyTally:
    tally = PropertyTally()
    for result in results:
        if is_unwinding_property(result):
            _tally_unwinding_assertion(tally, result)
        else:
            _tally_real_property(tally, result)
    return tally


def _same_path(first: str | None, second: str | None) -> bool:
    if not first or not second:
        return False
    return os.path.normpath(first).removeprefix("./") == os.path.normpath(second).removeprefix("./")


def count_listed_harness_assertions(results: list[dict], harness: str) -> int:
    listed = 0
    for result in results:
        location = location_from_cbmc(result.get("sourceLocation"))
        if (
            location is not None
            and location.function == HARNESS_ENTRY_POINT
            and _same_path(location.file, harness)
            and property_class(result.get("property"), result.get("description")) == HARNESS_ASSERTION_CLASS
        ):
            listed += 1
    return listed


def _is_a_claim(result: dict, editable: Collection[str]) -> bool:
    if property_class(result.get("property"), result.get("description")) not in CLASSES_OF_CLAIMS or _is_of_a_library_model(result):
        return False
    location = location_from_cbmc(result.get("sourceLocation"))
    return location is None or not any(_same_path(location.file, source) for source in editable)


def count_claims(results: list[dict], editable: Collection[str]) -> int:
    return sum(_is_a_claim(result, editable) for result in results)
