from __future__ import annotations

import hashlib
import re
import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import IntFlag

from leanc.backends.cbmc.replay_inputs import ALLOCATION_ID, HEADER, InputSites, ReplayInputs, ValueKind

__all__ = [
    "MAX_FURTHER_PATHS",
    "MAX_PATHS",
    "MAX_REQUEST_BYTES",
    "NativeRun",
    "NO_VALUE_SHOWN",
    "ReplayLimits",
    "ReplayOption",
    "RunEndings",
    "constants_spelled_in",
    "listed_values",
    "paths_that_fit",
    "replay_request",
    "run_endings",
]

MAX_PATHS = 32
MAX_FURTHER_PATHS = 256
MAX_REQUEST_BYTES = 32 * 1024 * 1024
MAX_CONSTANTS = 4096
MOST_NUMBERS_OF_A_RUN = 128
REQUEST = "<QIIIIIIII"
WORD_BITS = 64
WORD_BYTES = 8
FLOAT_FORMATS = {4: "<f", 8: "<d"}
MAX_LISTED_INPUTS = 6
MAX_LISTED_PARTS = 8
ALLOCATED = "malloc()"
NO_VALUE_SHOWN = "it reads no value that can be shown"
CONSTANT_RE = re.compile(r"(?<![\w.])(?P<number>0[xX][0-9a-fA-F]{1,16}|0[bB][01]{1,64}|[0-9]{1,24})[uUlL]*(?![\w.])|'(?P<letter>[^'\\\n])'")
OCTAL_RE = re.compile(r"0[0-7]+")
BASE_BY_PREFIX = {"0x": 16, "0b": 2}
_NUMBERS = r"(?: [0-9]+:[0-9]+)*"
RUN_ENDINGS_RE = re.compile(rf"(?P<codes>(?:[0-9]+c? )*)(?:\n(?P<taken>(?:[0-9a-f]{{2}})*))?(?P<finished>(?:\nc?{_NUMBERS};{_NUMBERS};(?:[0-9a-f]{{2}})*+)*)(?:\n=(?P<reached>[0-9]+))?")
FROM_A_COMPARISON = COPY = "c"
LEAF_RE = re.compile(rf"[^{re.escape(ValueKind.CONTINUED)}]{re.escape(ValueKind.CONTINUED)}*")


class ReplayOption(IntFlag):
    NONE = 0
    KEEPS_RUNS = 1
    REPLAYS_EVERY_PATH = 2
    BLOCKS_MAY_BE_REMOVED = 4


@dataclass(frozen=True)
class ReplayLimits:
    memory_mb: int
    run_s: float
    total_s: float


@dataclass(frozen=True)
class NativeRun:
    inputs: tuple[tuple[int, int], ...]
    looks: tuple[tuple[int, int], ...]
    is_copy: bool = False
    taken: bytes = b""

    @property
    def is_cut(self) -> bool:
        return max(len(self.inputs), len(self.looks)) >= MOST_NUMBERS_OF_A_RUN


@dataclass(frozen=True)
class RunEndings:
    codes: tuple[int, ...] = ()
    taken: bytes = b""
    from_comparisons: int = 0
    finished: tuple[NativeRun, ...] = ()
    reached: int = 0

    def with_those_of(self, others: RunEndings, paths: int) -> RunEndings:
        codes, finished = (*self.codes[:paths], *others.codes), (*self.finished, *others.finished)
        return replace(self, codes=codes, finished=finished, reached=self.reached | others.reached)


def _constant(found: re.Match) -> int:
    if found["letter"]:
        return ord(found["letter"])
    number = found["number"].lower()
    base = 8 if OCTAL_RE.fullmatch(number) else BASE_BY_PREFIX.get(number[:2], 10)
    return int(number, base)


def constants_spelled_in(texts: Iterable[str]) -> list[int]:
    values = {_constant(found) for text in texts for found in CONSTANT_RE.finditer(text)}
    return sorted(value for value in values if value < 1 << WORD_BITS)[:MAX_CONSTANTS]


def paths_that_fit(paths: Sequence[ReplayInputs], most: int) -> list[ReplayInputs]:
    kept: list[ReplayInputs] = []
    room = MAX_REQUEST_BYTES // 2
    for inputs in paths[:most]:
        room -= len(inputs.data)
        if room < 0:
            break
        kept.append(inputs)
    return kept


def replay_request(
    paths: Sequence[ReplayInputs],
    *,
    copies: int,
    constants: Sequence[int],
    harness_text: str,
    limits: ReplayLimits,
    options: ReplayOption = ReplayOption.NONE,
    place: int = 0,
) -> bytes:
    seed = hashlib.sha256(harness_text.encode("utf-8")).digest()[:WORD_BYTES]
    times_ms = (int(limits.run_s * 1000), int(limits.total_s * 1000))
    header = struct.pack(
        REQUEST, int.from_bytes(seed, "little"), len(paths), copies, len(constants), limits.memory_mb, *times_ms,
        options, place,
    )
    words = struct.pack(f"<{len(paths) + len(constants)}Q", *(len(inputs.data) for inputs in paths), *constants)
    return b"".join([header, words, *(inputs.data for inputs in paths)])


def _shown_part(kind: str, content: bytes) -> str:
    if kind == ValueKind.FLOAT:
        return repr(struct.unpack(FLOAT_FORMATS[len(content)], content)[0])
    return str(int.from_bytes(content, "little", signed=kind == ValueKind.SIGNED))


def _shown_value(content: bytes, shape: str) -> str:
    parts = [_shown_part(leaf[0][0], content[leaf.start() : leaf.end()]) for leaf in LEAF_RE.finditer(shape)]
    if len(parts) == 1:
        return parts[0]
    more = ", ..." if len(parts) > MAX_LISTED_PARTS else ""
    return "{" + ", ".join(parts[:MAX_LISTED_PARTS]) + more + "}"


def _numbers(printed: str) -> tuple[tuple[int, int], ...]:
    pairs = (pair.split(":") for pair in printed.split())
    return tuple((int(number), int(value)) for number, value in pairs)


def run_endings(printed: str) -> RunEndings:
    read = RUN_ENDINGS_RE.fullmatch(printed)
    if read is None:
        return RunEndings()
    codes = tuple(int(code.removesuffix(FROM_A_COMPARISON)) for code in read["codes"].split())
    finished = (line.split(";") for line in read["finished"].splitlines()[1:])
    runs = tuple(
        NativeRun(_numbers(inputs.removeprefix(COPY)), _numbers(looks), inputs.startswith(COPY), bytes.fromhex(taken))
        for inputs, looks, taken in finished
    )
    return RunEndings(codes, bytes.fromhex(read["taken"] or ""), read["codes"].count(FROM_A_COMPARISON), runs, int(read["reached"] or 0))


def listed_values(taken: bytes, sites: InputSites, paths: Sequence[ReplayInputs]) -> str:
    names = {ALLOCATION_ID: ALLOCATED} | {number: f"{name}()" for name, number in sites.functions.items()}
    names |= {number: place.name for place, number in sites.variables.items() if number is not None}
    shapes = {identifier: shape.decode("ascii") for inputs in paths for identifier, _, shape in _records(inputs.data)}
    shown = [
        f"{names[identifier]}={_shown_value(content, shapes[identifier])}"
        for identifier, content, _ in _records(taken)
        if content and identifier in names and len(shapes.get(identifier, "")) == len(content)
    ]
    more = [f"and {len(shown) - MAX_LISTED_INPUTS} more"] if len(shown) > MAX_LISTED_INPUTS else []
    return ", ".join([*shown[:MAX_LISTED_INPUTS], *more]) or NO_VALUE_SHOWN


def _records(data: bytes) -> Iterable[tuple[int, bytes, bytes]]:
    position = 0
    while position + struct.calcsize(HEADER) <= len(data):
        identifier, _, size = struct.unpack_from(HEADER, data, position)
        start = position + struct.calcsize(HEADER)
        position = start + 2 * size
        if position <= len(data):
            yield identifier, data[start : start + size], data[start + size : position]
