from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from leanc.foundation.status import EXIT_CODES, Outcome, Status, is_success

GATE_FIELDS = 2
GATE_SEPARATOR = ":"
NOT_REFUSING = frozenset({Outcome.PASS.value, Outcome.SKIPPED.value})
ATTACK_SETS = frozenset({"atk", "atk2", "gaps"})
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")
REQUIRED_FIELDS = frozenset({"class", "exit_code", "status", "gates"})
DIGEST_FIELD = "digest"
REASONS_FIELD = "reasons"


class PinClass(str, Enum):
    PINNED = "pinned"
    ATTACK = "attack"


class PinsFormatError(ValueError):
    pass


@dataclass(frozen=True)
class Gate:
    stage: str
    outcome: str

    @property
    def refuses(self) -> bool:
        return self.outcome not in NOT_REFUSING


@dataclass(frozen=True)
class Pin:
    pin_class: PinClass
    exit_code: int
    status: str
    gates: tuple[Gate, ...]
    digest: str | None
    reasons: tuple[str, ...] | None = ()


@dataclass(frozen=True)
class Observation:
    key: str
    exit_code: int | None = None
    status: str | None = None
    gates: tuple[Gate, ...] = ()
    reasons: tuple[str, ...] = ()
    error: str | None = None
    seconds: float = 0.0


def _gate(raw: object, key: str) -> Gate:
    if not (isinstance(raw, list) and len(raw) == GATE_FIELDS and all(isinstance(v, str) for v in raw)):
        raise PinsFormatError(f"{key}: gate entry {raw!r} is not [stage, outcome]")
    if not all(v.isprintable() for v in raw):
        raise PinsFormatError(f"{key}: gate entry {raw!r} is not printable")
    return Gate(raw[0], raw[1])


def _fields_problem(raw: object, complete: bool) -> str | None:
    if not isinstance(raw, dict):
        return "entry is not an object"
    required = REQUIRED_FIELDS | {DIGEST_FIELD} if complete else REQUIRED_FIELDS
    if not required <= set(raw) <= REQUIRED_FIELDS | {DIGEST_FIELD, REASONS_FIELD}:
        return f"entry fields must be {', '.join(sorted(required))}"
    return None


def _status(raw: dict, key: str) -> Status:
    if not isinstance(raw["status"], str) or raw["status"] not in Status.__members__:
        raise PinsFormatError(f"{key}: status {raw['status']!r} is not a leanc status")
    status = Status[raw["status"]]
    exit_code = raw["exit_code"]
    if isinstance(exit_code, bool) or not isinstance(exit_code, int) or exit_code != EXIT_CODES[status]:
        raise PinsFormatError(f"{key}: exit_code {exit_code!r} is not the exit code of {status.value}")
    return status


def _pin_class(raw: dict, key: str) -> PinClass:
    if raw["class"] not in {c.value for c in PinClass}:
        raise PinsFormatError(f"{key}: unknown class {raw['class']!r}")
    pin_class = PinClass(raw["class"])
    if pin_class is PinClass.ATTACK and key.split("/")[0] not in ATTACK_SETS:
        raise PinsFormatError(f"{key}: class attack only in sets {', '.join(sorted(ATTACK_SETS))}")
    return pin_class


def _is_hex_digest(digest: object) -> bool:
    return isinstance(digest, str) and DIGEST_PATTERN.fullmatch(digest) is not None


def _digest(raw: dict, key: str, complete: bool) -> str | None:
    digest = raw.get(DIGEST_FIELD)
    if (complete or digest is not None) and not _is_hex_digest(digest):
        raise PinsFormatError(f"{key}: digest {digest!r} is not a sha256 hex digest")
    return digest


def _reasons_problem(reasons: object, status: Status, gates: tuple[Gate, ...]) -> str | None:
    if is_success(status):
        return "a success has no reasons"
    if not (isinstance(reasons, list) and reasons and all(isinstance(r, str) and r.isprintable() for r in reasons)):
        return "reasons is not a non-empty list of printable strings"
    if reasons != sorted(set(reasons)):
        return "reasons are not sorted and unique"
    unexplained = [g.stage for g in gates if g.refuses and not any(r.startswith(g.stage + GATE_SEPARATOR) for r in reasons)]
    return f"no reason names gate {', '.join(unexplained)}" if unexplained else None


def _reasons(raw: dict, key: str, status: Status, gates: tuple[Gate, ...], complete: bool) -> tuple[str, ...] | None:
    if REASONS_FIELD not in raw and (is_success(status) or not complete):
        return () if is_success(status) else None
    problem = _reasons_problem(raw.get(REASONS_FIELD), status, gates)
    if problem:
        raise PinsFormatError(f"{key}: {problem}")
    return tuple(raw[REASONS_FIELD])


def _pin(key: str, raw: object, complete: bool) -> Pin:
    if not key.isprintable():
        raise PinsFormatError(f"pins key {ascii(key)} is not printable")
    problem = _fields_problem(raw, complete)
    if problem:
        raise PinsFormatError(f"{key}: {problem}")
    if not isinstance(raw["gates"], list):
        raise PinsFormatError(f"{key}: gates is not a list")
    status = _status(raw, key)
    gates = tuple(_gate(g, key) for g in raw["gates"])
    reasons = _reasons(raw, key, status, gates, complete)
    return Pin(_pin_class(raw, key), raw["exit_code"], status.value, gates, _digest(raw, key, complete), reasons)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    seen: dict[str, object] = {}
    for key, value in pairs:
        if key in seen:
            raise PinsFormatError(f"duplicate key {key!r}")
        seen[key] = value
    return seen


def parse_pins(text: str, complete: bool = True) -> dict[str, Pin]:
    try:
        raw = json.loads(text, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as exc:
        raise PinsFormatError(f"pins file is not JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise PinsFormatError("pins file is not a JSON object")
    return {key: _pin(key, value, complete) for key, value in raw.items()}


def load_pins(path: Path) -> dict[str, Pin]:
    text = path.read_text(encoding="utf-8")
    pins = parse_pins(text)
    if text != dump_pins(pins):
        raise PinsFormatError(f"{path} is not in canonical form (dump_pins); rewrite it with dump_pins")
    return pins


def _pin_json(pin: Pin) -> dict:
    entry = {
        "class": pin.pin_class.value,
        "digest": pin.digest,
        "exit_code": pin.exit_code,
        "status": pin.status,
        "gates": [[g.stage, g.outcome] for g in pin.gates],
    }
    return entry | {REASONS_FIELD: list(pin.reasons)} if pin.reasons else entry


def dump_pins(pins: dict[str, Pin]) -> str:
    rows = [f"  {json.dumps(key)}: {json.dumps(_pin_json(pins[key]), sort_keys=True)}" for key in sorted(pins)]
    return "{\n" + ",\n".join(rows) + "\n}\n" if rows else "{}\n"


def pin_problem(key: str, pin: Pin) -> str | None:
    try:
        _pin(key, _pin_json(pin), complete=True)
    except PinsFormatError as exc:
        return str(exc)
    return None


def observed_pin(observation: Observation, previous: Pin | None, digest: str) -> Pin:
    pin_class = previous.pin_class if previous else PinClass.PINNED
    return Pin(pin_class, observation.exit_code, observation.status, observation.gates, digest, observation.reasons)


def render_gates(gates: tuple[Gate, ...]) -> str:
    return " ".join(f"{g.stage}={g.outcome}" for g in gates) or "-"


def gate_differences(pinned: tuple[Gate, ...], observed: tuple[Gate, ...], left: str, right: str) -> list[str]:
    if [g.stage for g in pinned] != [g.stage for g in observed]:
        return [f"gates {left}=[{render_gates(pinned)}] {right}=[{render_gates(observed)}]"]
    return [
        f"gate {p.stage} {left}={p.outcome} {right}={o.outcome}"
        for p, o in zip(pinned, observed)
        if p.outcome != o.outcome
    ]


def reason_differences(pinned: tuple[str, ...], observed: tuple[str, ...], left: str, right: str) -> list[str]:
    gone, new = sorted(set(pinned) - set(observed)), sorted(set(observed) - set(pinned))
    return [f"reason {reason} only {left}" for reason in gone] + [f"reason {reason} only {right}" for reason in new]


def digest_difference(pin: Pin | None, digest: str) -> str | None:
    if pin is None or pin.digest == digest:
        return None
    return f"digest pinned={pin.digest} observed={digest}"


def differences(pin: Pin | None, observation: Observation) -> list[str]:
    if observation.error is not None:
        return [observation.error]
    if pin is None:
        return ["project without a pin"]
    found = []
    if pin.exit_code != observation.exit_code:
        found.append(f"exit_code pinned={pin.exit_code} observed={observation.exit_code}")
    if pin.status != observation.status:
        found.append(f"status pinned={pin.status} observed={observation.status}")
    found += gate_differences(pin.gates, observation.gates, "pinned", "observed")
    return found + reason_differences(pin.reasons or (), observation.reasons, "pinned", "observed")
