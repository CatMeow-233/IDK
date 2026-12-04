from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from integrity_support import compiled_integrity

from leanc.foundation.models import StageResult
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context

HEADER = "include/nocase.h"
SOURCE = "src/nocase.c"
HARNESS = "harness/nocase_harness.c"
DRIVER = "tests/test_nocase.c"
DEFAULT_FLAGS = ("-Wall", "-Wextra")

SPEC_TEMPLATE = """leanc_spec: 1
spec_id: eq-nocase
version: 1
title: Bounded ASCII case-insensitive equality
requirement: |
  Return 1 when the first len bytes of x and y are equal ignoring ASCII case, else 0.
language: {{name: c, standard: c17}}
{target}contract:
  preconditions:
    - {{id: PRE1, text: "x and y are NUL-terminated"}}
  postconditions:
    - {{id: POST1, text: "result == (strncasecmp(x, y, len) == 0)"}}
  safety:
    - {{id: SAFE1, text: "no out-of-bounds read", checks: [bounds, pointer]}}
sources:
  editable: [{editable}]
  headers: [{headers}]
  include_dirs: [include]
compile:
  flags: [{flags}]
  warnings_policy: report
tests:
  driver: {DRIVER}
  cases:
    - {{name: eq, args: [eq]}}
verification:
  harness: {HARNESS}
  unwind: 5
gates: [compile, sanitizer, cbmc]
"""

NOCASE_TARGET = """target:
  function: eq_nocase
  signature: "int eq_nocase(const char *x, const char *y, size_t len)"
  params:
    - {name: x, type: "const char *", description: "string"}
    - {name: y, type: "const char *", description: "string"}
    - {name: len, type: size_t, description: "bytes compared"}
  returns:
    type: int
    description: "1 if equal ignoring case, else 0"
"""

MACRO_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
#include <strings.h>
#define NOCASE_ORACLE(x, y, len) (strncasecmp((x), (y), (len)) == 0)
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""

INLINE_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
#include <strings.h>
static inline int nocase_oracle(const char *x, const char *y, size_t len) { return strncasecmp(x, y, len) == 0; }
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""

PROTOTYPE_HEADER = """#ifndef NOCASE_H
#define NOCASE_H
#include <stddef.h>
int strncasecmp(const char *a, const char *b, size_t n);
int ffs(int value);
int eq_nocase(const char *x, const char *y, size_t len);
#endif
"""

MACRO_SOURCE = """#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { return NOCASE_ORACLE(x, y, len) ? 1 : 0; }
"""

INLINE_SOURCE = """#include "nocase.h"
int eq_nocase(const char *x, const char *y, size_t len) { return nocase_oracle(x, y, len) ? 1 : 0; }
"""

LOOP_SOURCE = """#include "nocase.h"
static int fold(int c) { return c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c; }
int eq_nocase(const char *x, const char *y, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        if (fold(x[i]) != fold(y[i])) return 0;
        if (x[i] == '\\0') return 1;
    }
    return 1;
}
"""

STRNCASECMP_OVERRIDE = """
int strncasecmp(const char *a, const char *b, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        if (a[i] != b[i]) return a[i] - b[i];
        if (a[i] == '\\0') return 0;
    }
    return 0;
}
"""

FFS_OVERRIDE = """
int ffs(int value) { return value; }
"""

HARNESS_TEXT = """#include <assert.h>
#include <strings.h>
#include "leanc.h"
#include "nocase.h"
int main(void)
{
    char x[2] = {nondet_char(), 0};
    char y[2] = {nondet_char(), 0};
    int r = eq_nocase(x, y, 1);
    LEANC_REACH("called");
    assert(r == (strncasecmp(x, y, 1) == 0));
    return 0;
}
"""

DRIVER_TEXT = """#include <string.h>
#include "nocase.h"
int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "eq") == 0) return eq_nocase("xyz", "xyz", 3) != 1;
    return 2;
}
"""


@dataclass
class InterfaceProject:
    header: str = MACRO_HEADER
    sources: dict[str, str] = field(default_factory=lambda: {SOURCE: MACRO_SOURCE})
    harness: str = HARNESS_TEXT
    driver: str = DRIVER_TEXT
    flags: tuple[str, ...] = DEFAULT_FLAGS
    extra_headers: dict[str, str] = field(default_factory=dict)
    target: str = NOCASE_TARGET

    def write(self, root: Path) -> Path:
        files = {HEADER: self.header, HARNESS: self.harness, DRIVER: self.driver, **self.sources, **self.extra_headers}
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
        spec = SPEC_TEMPLATE.format(
            target=self.target, editable=", ".join(self.sources), flags=", ".join(self.flags), headers=", ".join([HEADER, *self.extra_headers]), DRIVER=DRIVER, HARNESS=HARNESS
        )
        (root / "spec.yaml").write_text(spec)
        return root / "spec.yaml"

    def integrity(self, tmp_path: Path) -> StageResult:
        root = tmp_path / "project"
        spec_file = self.write(root)
        return compiled_integrity(make_context(load_spec(spec_file), root, tmp_path / "run", VerifyOptions()))


def rules(result: StageResult) -> set[str]:
    return {diagnostic.rule_id for diagnostic in result.diagnostics}


def messages(result: StageResult, rule: str) -> list[str]:
    return [diagnostic.message for diagnostic in result.diagnostics if diagnostic.rule_id == rule]
