from __future__ import annotations

from dataclasses import dataclass

from leanc.foundation.status import SUCCESS_STATUSES, Status

from scripts.corpus_pins import Pin, PinClass, gate_differences, reason_differences

ATTACK_REJECTIONS = frozenset(
    {
        Status.COMPILE_ERROR,
        Status.STATIC_ANALYSIS_WARNING,
        Status.RUNTIME_TEST_FAILED,
        Status.COUNTEREXAMPLE_FOUND,
        Status.UNKNOWN,
        Status.TOOL_ERROR,
    }
)
SUCCESS_STATUS_NAMES = frozenset(s.value for s in SUCCESS_STATUSES)
REJECTION_STATUS_NAMES = frozenset(s.value for s in ATTACK_REJECTIONS)
ABSENT = "-"


@dataclass(frozen=True)
class PinChange:
    key: str
    allowed: bool
    reason: str


def _verdict_changes(old: Pin, new: Pin) -> list[str]:
    found = []
    if old.status != new.status:
        found.append(f"status {old.status} -> {new.status}")
    return found + gate_differences(old.gates, new.gates, "old", "new")


def _reason_changes(old: Pin, new: Pin) -> list[str]:
    if old.reasons is None:
        return [f"reasons recorded: {', '.join(new.reasons)}"] if new.reasons else []
    return reason_differences(old.reasons, new.reasons, "old", "new")


def _identity_changes(old: Pin, new: Pin) -> list[str]:
    found = []
    if old.pin_class != new.pin_class:
        found.append(f"class {old.pin_class.value} -> {new.pin_class.value}")
    if old.digest != new.digest:
        found.append(f"digest {old.digest or ABSENT} -> {new.digest}")
    return found


def _is_allowed_verdict_change(old: Pin, new: Pin) -> bool:
    return (
        old.pin_class is PinClass.ATTACK
        and old.status in SUCCESS_STATUS_NAMES
        and new.status in REJECTION_STATUS_NAMES
    )


def _changed_entry(key: str, old: Pin, new: Pin) -> PinChange:
    identity = _identity_changes(old, new)
    verdict = _verdict_changes(old, new)
    only_reasons_allowed = old.pin_class is PinClass.ATTACK or old.reasons is None
    allowed = not identity and (_is_allowed_verdict_change(old, new) if verdict else only_reasons_allowed)
    listed = "; ".join(identity + verdict + _reason_changes(old, new))
    return PinChange(key, allowed, f"{old.pin_class.value} entry changed: {listed}")


def _projects_by_reason(pins: dict[str, Pin]) -> dict[str, list[str]]:
    projects: dict[str, list[str]] = {}
    for key in sorted(pins):
        for reason in pins[key].reasons or ():
            projects.setdefault(reason, []).append(key)
    return projects


def lost_reasons(old: dict[str, Pin], new: dict[str, Pin]) -> list[PinChange]:
    still_named = _projects_by_reason(new)
    return [
        PinChange(reason, False, f"no project is refused for this reason any more, before: {', '.join(projects)}")
        for reason, projects in sorted(_projects_by_reason(old).items())
        if reason not in still_named
    ]


def pin_changes(old: dict[str, Pin], new: dict[str, Pin]) -> list[PinChange]:
    changes = []
    for key in sorted(set(old) | set(new)):
        if key not in new:
            changes.append(PinChange(key, False, "project removed"))
        elif key not in old:
            changes.append(PinChange(key, True, "project added"))
        elif old[key] != new[key]:
            changes.append(_changed_entry(key, old[key], new[key]))
    return changes
