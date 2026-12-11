from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path

from leanc.cli import main

TARGET = "crc_two"
ORACLE = "crc32"
HEADER = "include/crc.h"
SOURCE = "src/crc.c"
HARNESS = "harness/crc_harness.c"
DRIVER = "tests/test_crc.c"
HARNESS_LABEL = f"the verification harness {HARNESS}"
DRIVER_LABEL = f"the test driver {DRIVER}"
APPROVE_ANSWER = "approve\n"
TOOL_ERROR_EXIT = 30

SPEC_HEAD = """leanc_spec: 1
spec_id: crc-two
version: 1
title: CRC-32 of two bytes
requirement: |
  Return the CRC-32 of the two bytes at b.
language: {name: c, standard: c17}
target:
  function: crc_two
  signature: "unsigned long crc_two(const unsigned char *b)"
  params:
    - {name: b, type: "const unsigned char *", description: "two readable bytes"}
  returns:
    type: unsigned long
    description: "crc32(0, b, 2)"
contract:
  preconditions:
    - {id: PRE1, text: "b points to two readable bytes"}
  postconditions:
    - {id: POST1, text: "result == crc32(0, b, 2)"}
  safety:
    - {id: SAFE1, text: "no out-of-bounds read", checks: [bounds, pointer]}
sources:
  editable: [src/crc.c]
  headers: [include/crc.h]
  include_dirs: [include]
compile:
  flags: [-Wall, -Wextra, -Wpedantic]
  warnings_policy: report
"""
SPEC_TESTS = """tests:
  driver: tests/test_crc.c
  cases:
    - {name: zero, args: [zero]}
  sanitizers: [address, undefined, leak]
"""
SPEC_VERIFICATION = """verification:
  harness: harness/crc_harness.c
  unwind: 5
  timeout_s: 120
"""
FULL_GATES = "gates: [compile, sanitizer, cbmc]\n"
COMPILE_GATE = "gates: [compile]\n"

HEADER_TEXT = """#ifndef CRC_H
#define CRC_H
unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len);
unsigned long crc_two(const unsigned char *b);
{extra}#endif
"""

ORACLE_HARNESS = """#include <assert.h>
#include "leanc.h"
#include "crc.h"
int main(void)
{
    unsigned char b[2];
    b[0] = (unsigned char)nondet_char();
    b[1] = (unsigned char)nondet_char();
    unsigned long r = crc_two(b);
    LEANC_REACH("called");
    assert(r == crc32(0, b, 2));
    return 0;
}
"""

OWN_ORACLE_HARNESS = """#include <assert.h>
#include "leanc.h"
#include "crc.h"
static unsigned long oracle(const unsigned char *b) { return (unsigned long)b[0] + b[1]; }
int main(void)
{
    unsigned char b[2];
    b[0] = (unsigned char)nondet_char();
    b[1] = (unsigned char)nondet_char();
    unsigned long r = crc_two(b);
    LEANC_REACH("called");
    assert(r == oracle(b));
    return 0;
}
"""

DRIVER_TEXT = """#include <string.h>
#include "crc.h"
int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != crc_two(zero);
    return 2;
}
"""

SOURCE_TEXT = """#include "crc.h"
unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len)
{
    crc = ~crc & 0xffffffffUL;
    for (unsigned int i = 0; i < len; i++) {
        crc ^= buf[i];
        for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xedb88320UL & (0UL - (crc & 1UL)));
    }
    return ~crc & 0xffffffffUL;
}
unsigned long crc_two(const unsigned char *b) { return crc32(0, b, 2); }
"""


@dataclass(frozen=True)
class Project:
    root: Path

    @property
    def spec(self) -> str:
        return str(self.root / "spec.yaml")


class TerminalInput(io.StringIO):
    def isatty(self) -> bool:
        return True


def write_project(
    root: Path,
    *,
    harness: str | None = ORACLE_HARNESS,
    driver: str | None = DRIVER_TEXT,
    header_extra: str = "",
    source: str | None = SOURCE_TEXT,
    spec_edits: tuple[tuple[str, str], ...] = (),
    extra_files: dict[str, str] | None = None,
) -> Project:
    spec = SPEC_HEAD + (SPEC_TESTS if driver is not None else "")
    spec += SPEC_VERIFICATION if harness is not None else ""
    spec += FULL_GATES if harness is not None and driver is not None else COMPILE_GATE
    for old, new in spec_edits:
        assert old in spec
        spec = spec.replace(old, new)
    files = {"spec.yaml": spec, HEADER: HEADER_TEXT.replace("{extra}", header_extra), **(extra_files or {})}
    if harness is not None:
        files[HARNESS] = harness
    if driver is not None:
        files[DRIVER] = driver
    if source is not None:
        files[SOURCE] = source
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Project(root)


def review(capsys, project: Project, *extra: str) -> tuple[int, dict | str, str]:
    rc = main(["spec", "review", project.spec, *extra])
    captured = capsys.readouterr()
    out = json.loads(captured.out) if "--json" in extra else captured.out
    return rc, out, captured.err


def review_json(capsys, project: Project) -> tuple[int, dict]:
    rc, data, _ = review(capsys, project, "--json")
    assert isinstance(data, dict)
    return rc, data["editable_definitions"]


def names(definitions: dict) -> list[str]:
    return [entry["name"] for entry in definitions["names"]]


def entry(definitions: dict, name: str) -> dict:
    return next(e for e in definitions["names"] if e["name"] == name)


def program(definitions: dict, label: str) -> dict:
    return next(p for p in definitions["programs"] if p["program"] == label)


def approve_interactively(monkeypatch, capsys, project: Project) -> tuple[int, str]:
    monkeypatch.setattr("sys.stdin", TerminalInput(APPROVE_ANSWER))
    rc = main(["spec", "approve", project.spec, "--by", "reviewer"])
    return rc, capsys.readouterr().err


def tree_digest(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "dir"
        for path in sorted(root.rglob("*"))
    }
