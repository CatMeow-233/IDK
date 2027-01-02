from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest
from wp_support import PASS_CONSOLE, PASSING, SMOKE_GOAL, fake_framac, fake_run

from leanc.backends.wp import run_wp
from leanc.backends.wp.installation import framac_libc_dir
from leanc.backends.wp.library_contracts import OTHER_CONTRACT, SILENT_ABOUT_ERRNO
from leanc.foundation.status import Outcome
from leanc.rules.frama_c_library import ACCEPTED_CONTRACTS, COMPARED_CONTRACTS, CONTRACTS_WITHOUT_A_RESULT
from leanc.toolchain.framac import find_framac
from leanc.toolchain.tools import find_clang

FIXTURES = Path(__file__).parent / "fixtures" / "library_contracts"
PINS = FIXTURES / "contracts.json"
RULE = "-" * 80
REPORT = (
    f"{RULE}\n--- Properties of Function '{{function}}'\n{RULE}\n\n[ Extern  ] Post-condition 'errno_set'\n"
    "            ensures errno_set: __fc_errno == 22\n            Unverifiable but considered Valid.\n\n"
    f"{RULE}\n--- Status Report Summary\n{RULE}\n     1 Considered valid\n     1 Total\n{RULE}\n"
)
TEXT = """\
# 1 "src/impl.c"
int add(int a, int b) {{
 {statement}
 return a + b; }}
# 1 "/fake/share/frama-c/libc/stdlib.h" 1 3
extern long strtol
  (const char *text, char **end, int base);
extern int printf(const char *format, ...); extern int snprintf(char *s, unsigned long n, const char *format, ...); extern int abs(int j); extern int __fc_errno;
"""
CONTRACT_RE = r"(/\*@(?:(?!\*/).)*\*/)\s*((?:extern |__FC_EXTERN_FOR_MACRO\(\w+\) )[^;{{}}]*?\b{}\s*\([^;]*;)"
GENERATED_CONTRACT_RE = r"(/\*@(?:(?!\*/).)*\*/)\s*(int {}_va_\d+\([^;]*;)"
NEVER_RETURNS = "ensures never_terminates: \\false;"


def _library_run(fake_framac, function: str, statement: str, **report):
    text = TEXT.format(statement=statement)
    escaped = text.replace("{", "{{").replace("}", "}}")
    texts = {"unit_text": escaped, "pass_text": escaped}
    report = {"stdout": REPORT.format(function=function), **report}
    smoke_tests = [fake_run({SMOKE_GOAL: "unknown"}, **texts)]
    return run_wp(fake_framac(PASSING, PASS_CONSOLE, clang_text=text, cpu_limited_runs=smoke_tests, property_report=report, **texts))


@pytest.mark.parametrize(
    ("function", "statement", "named"),
    [("strtol", 'a = strtol("1", 0, 10);', "strtol"), ("snprintf_va_1", 'a = snprintf(0, 0, "x");', "snprintf")],
)
def test_a_proof_from_a_library_contract_that_was_not_compared_is_not_accepted(fake_framac, function, statement, named):
    res = _library_run(fake_framac, function, statement)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    (gap,) = res.details["model_gaps"]
    assert gap == {"file": "src/impl.c", "line": 2, "problem": OTHER_CONTRACT.format(named), "rule_id": "library-contract", "editable": True}
    assert [failure.property_id for failure in res.failures] == ["model-gap:library-contract"] and res.details["precondition_witness"] is None


@pytest.mark.parametrize(("function", "statement", "gaps"), [
    ("abs", "a = abs(a);", []),
    ("abs", "a = abs(a) + __fc_errno;", []),
    ("printf_va_1", 'printf("%d", a);', []),
    ("printf_va_1", 'printf("%d", a); a = __fc_errno;', [(2, SILENT_ABOUT_ERRNO.format("printf"), "errno-after-library-call")]),
    ("of_the_project", "a = of_the_project(a);", []),
])
def test_a_compared_contract_is_accepted_where_errno_is_not_read(fake_framac, function, statement, gaps):
    res = _library_run(fake_framac, function, statement)
    assert res.outcome is (Outcome.INCONCLUSIVE if gaps else Outcome.PASS), res.summary
    assert [(gap["line"], gap["problem"], gap["rule_id"]) for gap in res.details["model_gaps"]] == gaps


@pytest.mark.parametrize(("statement", "named"), [("a = abs(a);", []), ('a = strtol("1", 0, 10);', ["strtol"])])
def test_without_a_list_of_the_contracts_every_library_function_the_project_names_counts(fake_framac, statement, named):
    res = _library_run(fake_framac, "abs", statement, timed_out=True, exit_code=None)
    assert res.outcome is (Outcome.INCONCLUSIVE if named else Outcome.PASS), res.summary
    assert [gap["problem"] for gap in res.details["model_gaps"]] == [OTHER_CONTRACT.format(name) for name in named]


@pytest.fixture
def contracts(needs_framac) -> dict[str, str]:
    fc = find_framac()
    headers = [path.read_text(encoding="utf-8") for path in sorted(Path(framac_libc_dir(fc)).glob("*.h"))]
    shown = subprocess.run([fc.frama_c, "-machdep", "x86_64", str(FIXTURES / "output.c"), "-print"], capture_output=True, text=True, check=True)
    texts = [(CONTRACT_RE, text) for text in headers] + [(GENERATED_CONTRACT_RE, shown.stdout)]
    found = {name: [match for form, text in texts for match in re.finditer(form.format(name), text, re.DOTALL)] for name in ACCEPTED_CONTRACTS}
    return {name: " ".join(" ".join(matches[0].groups()).split()) for name, matches in sorted(found.items())}


def test_every_accepted_contract_is_the_one_that_was_read(contracts):
    assert {name: hashlib.sha256(text.encode()).hexdigest() for name, text in contracts.items()} == json.loads(PINS.read_text())


def test_a_contract_that_was_not_compared_promises_nothing_about_a_result(contracts):
    assert COMPARED_CONTRACTS.isdisjoint(CONTRACTS_WITHOUT_A_RESULT)
    assert [name for name in CONTRACTS_WITHOUT_A_RESULT if "ensures" in contracts[name].replace(NEVER_RETURNS, "")] == []


@pytest.mark.parametrize("flags", [("-O0", "-fno-builtin"), ("-O2",)], ids=["library", "optimised"])
def test_the_c_library_keeps_what_the_compared_contracts_promise(tmp_path, needs_clang, flags):
    program = tmp_path / "agreement"
    built = subprocess.run([find_clang(), "-std=gnu17", *flags, str(FIXTURES / "agreement.c"), "-lm", "-o", str(program)], check=False)
    ran = subprocess.run([str(program)], capture_output=True, text=True)
    assert built.returncode == 0 and (ran.returncode, ran.stdout) == (0, "")
