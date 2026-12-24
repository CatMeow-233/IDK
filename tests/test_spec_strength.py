from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import leanc.pipeline.commands.strength as strength_command
import leanc.pipeline.strength as strength
from leanc import cli
from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.models import ApprovalCheck, StageResult, VerificationResult
from leanc.foundation.status import EXIT_USAGE, Outcome, Status, exit_code
from leanc.specs.loader import load_spec

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
SOURCE = "src/safe_array.c"
HEADER = "include/safe_array.h"
WEAK_COMPARISON = "idx > len"
PASS, FAIL = Outcome.PASS, Outcome.FAIL
PASSING = {"sanitizer": PASS, "cbmc": PASS}
NULL_CASE = '    - {name: "null", args: ["null"]}\n'
NULL_ASSERTION = "        assert(rc == SAFE_ARRAY_ERR_NULL);\n"


class FakeTools:
    def __init__(self, root: Path, judge):
        self.root = root
        self.judge = judge
        self.gates: list[list[str]] = []
        self.unchanged: dict[str, Outcome] = {}
        self.approvals: list[bool] = []

    def verify(self, spec_path, *, options, candidate, **_unused) -> VerificationResult:
        text = candidate[SOURCE]
        self.gates.append(options.gates)
        changed = text != (self.root / SOURCE).read_text(encoding="utf-8")
        gates = self.judge(text) if changed else {**dict.fromkeys(options.gates, PASS), **self.unchanged}
        outcomes = {"compile": PASS, "integrity": PASS, **gates}
        return VerificationResult(
            run_id="fake",
            spec_hash="0" * 64,
            status=Status.UNKNOWN,
            approval=ApprovalCheck(approved=self.approvals.pop(0) if self.approvals else not options.check_unapproved),
            stages=[StageResult(stage=name, outcome=outcome, summary=name) for name, outcome in outcomes.items()],
            source_hashes={HEADER: sha256_bytes((self.root / HEADER).read_bytes()), SOURCE: sha256_bytes(text.encode())},
        )


@pytest.fixture
def project(example_copy):
    root = example_copy("safe_array_get")
    _approve(root)
    return root


def _approve(root: Path) -> None:
    assert cli.main(["spec", "approve", str(root / "spec.yaml"), "--by", "t", "--yes"]) == 0


def _use_fake_gates(monkeypatch, root: Path, judge) -> FakeTools:
    tools = FakeTools(root, judge)
    monkeypatch.setattr(strength, "verify", tools.verify)
    return tools


def _use_fake_tools(monkeypatch, root: Path, judge) -> FakeTools:
    monkeypatch.setattr(
        strength.StrengthRun, "_object_digest", lambda self, ctx, sources: sources[SOURCE].replace("SAFE_ARRAY_OK", "0")
    )
    monkeypatch.setattr(strength.StrengthRun, "_compiled_functions", lambda self, ctx, rel: [f"{rel}:3:safe_array_get"])
    return _use_fake_gates(monkeypatch, root, judge)


def _strength(root: Path, *options: str) -> int:
    return cli.main(["spec", "strength", str(root / "spec.yaml"), *options])


def _record(root: Path, capsys, *options: str) -> dict:
    capsys.readouterr()
    assert _strength(root, "--json", *options) == 0
    return json.loads(capsys.readouterr().out)


def _with_verdict(record: dict, verdict: str) -> list[tuple[int, str, str]]:
    return [(m["line"], m["before"], m["after"]) for m in record["mutants"] if m["verdict"] == verdict]


def _caught_unless_weak(gate: str):
    return lambda text: {**PASSING, gate: PASS if WEAK_COMPARISON in text else FAIL}


def test_a_survivor_is_listed_and_the_project_the_approval_and_the_latest_run_stay(project, monkeypatch, capsys):
    _use_fake_tools(monkeypatch, project, lambda text: PASSING if WEAK_COMPARISON in text else {"sanitizer": FAIL, "cbmc": FAIL})
    before = {path: path.read_bytes() for path in project.rglob("*") if path.is_file()}
    record = _record(project, capsys)
    assert _with_verdict(record, "survived") == [(8, ">=", ">")]
    assert len(_with_verdict(record, "caught")) == len(record["mutants"]) - 1
    assert record["unchanged_object"] == 1 and record["not_started"] == 0 and record["stopped_by"] is None
    assert {path: path.read_bytes() for path in before} == before
    added = [path.name for path in project.rglob("*") if path.is_file() and path not in before]
    assert sorted(added) == ["leanc.log", "strength.json"]
    assert _strength(project) == 0
    text = capsys.readouterr().out
    assert "src/safe_array.c:8:13 safe_array_get() comparison: >=  ->  >  [sanitizer PASS, cbmc PASS]" in text
    assert "gates of the spec that were not asked: static_analysis\n" in text
    assert "a survivor is not always a wrong program" in text
    assert record["functions_not_judged"] == [] and strength_command.NOT_JUDGED not in text


def test_a_change_the_harness_misses_is_listed_although_a_test_catches_it(project, monkeypatch, capsys):
    _use_fake_tools(monkeypatch, project, lambda text: {"sanitizer": FAIL, "cbmc": PASS if WEAK_COMPARISON in text else FAIL})
    record = _record(project, capsys)
    assert _with_verdict(record, "formal-gate-passed") == [(8, ">=", ">")] and not _with_verdict(record, "survived")


@pytest.mark.parametrize("outcome", [Outcome.TIMEOUT, Outcome.INCONCLUSIVE, Outcome.ERROR, Outcome.SKIPPED])
def test_a_gate_without_a_verdict_neither_passes_nor_refutes(project, monkeypatch, capsys, outcome):
    _use_fake_tools(monkeypatch, project, lambda text: {"sanitizer": PASS, "cbmc": outcome})
    record = _record(project, capsys)
    assert {m["verdict"] for m in record["mutants"]} == {"no-verdict"}
    shown = None if outcome is Outcome.SKIPPED else outcome.value
    assert {m["outcomes"].get("cbmc") for m in record["mutants"]} == {shown}


@pytest.mark.parametrize("gate", ["compile", "integrity"])
def test_a_program_refused_before_the_judging_gates_is_not_judged(project, monkeypatch, capsys, gate):
    _use_fake_tools(monkeypatch, project, lambda text: {gate: FAIL})
    assert {m["verdict"] for m in _record(project, capsys)["mutants"]} == {"refused"}
    assert _strength(project) == 0
    text = capsys.readouterr().out
    assert "0 changed program(s) judged" in text and f"{strength_command.NOT_JUDGED}: {SOURCE}:3:safe_array_get\n" in text


def test_an_expensive_gate_judges_only_what_the_cheap_gates_pass(example_copy, monkeypatch, capsys):
    root = example_copy("wp_safe_array_get")
    _approve(root)
    tools = _use_fake_tools(monkeypatch, root, lambda text: {**_caught_unless_weak("cbmc")(text), "wp": Outcome.INCONCLUSIVE})
    record = _record(root, capsys, "--gates", "wp,cbmc,sanitizer")
    assert record["gates"] == ["sanitizer", "cbmc", "wp"]
    assert tools.gates.count(["compile", "sanitizer", "cbmc", "wp"]) == 2
    assert _with_verdict(record, "formal-gate-passed") == [(8, ">=", ">")]


def test_the_inductive_gate_brings_the_cbmc_gate_it_reads():
    spec = load_spec(EXAMPLES / "inductive_sponge" / "spec.yaml")
    assert strength.judging_gates(spec, ["inductive"]) == ["cbmc", "inductive"]


REPEATED_LAST = """#include "safe_array.h"

int safe_array_get(const int *arr, size_t len, size_t idx, int *out)
{
    size_t last;
    last = len;
    last = idx;
    *out = arr[last];
    return SAFE_ARRAY_OK;
}
"""


def test_changes_that_do_not_build_or_vanish_when_optimised_are_dropped(project, needs_clang, monkeypatch, capsys):
    (project / SOURCE).write_text(REPEATED_LAST, encoding="utf-8")
    _use_fake_gates(monkeypatch, project, lambda text: PASSING)
    record = _record(project, capsys)
    judged = {(line, before) for line, before, _after in _with_verdict(record, "survived")}
    assert judged == {(4, ""), (7, "last = idx"), (8, "*out = arr[last]")}
    assert (record["generated"], record["unchanged_object"], record["not_built"]) == (7, 2, 2)


UNUSUAL_FUNCTIONS = """#include "safe_array.h"
#define SAME(name) static int name(int value) { return value; }
SAME(same)
static int (is_null)(const void *pointer)
{
    return pointer == NULL;
}
static __attribute__((always_inline)) inline int beyond(idx, len)
    size_t idx, len;
{
    return idx >= len;
}
int safe_array_get(const int *arr, size_t len, size_t idx, int *out)
{
    if (is_null(arr) || is_null(out) || beyond(idx, len)) {
        return SAFE_ARRAY_ERR_NULL;
    }
    *out = same(arr[idx]);
    return SAFE_ARRAY_OK;
}
"""
SECOND_SOURCE = "src/counter.c"
SAME_NAME_ELSEWHERE = """static int is_null(int value)
{
    return value == 0;
}
int counter_is_null(int value)
{
    return is_null(value);
}
"""


def _add_second_source(root: Path, text: str) -> None:
    (root / SECOND_SOURCE).write_text(text, encoding="utf-8")
    spec = root / "spec.yaml"
    spec.write_text(spec.read_text(encoding="utf-8").replace(f"[{SOURCE}]", f"[{SOURCE}, {SECOND_SOURCE}]"), encoding="utf-8")


def test_compiled_functions_that_no_change_reaches_are_named(project, needs_clang, monkeypatch, capsys):
    (project / SOURCE).write_text(UNUSUAL_FUNCTIONS, encoding="utf-8")
    _add_second_source(project, SAME_NAME_ELSEWHERE)
    _use_fake_gates(monkeypatch, project, lambda text: PASSING)
    record = _record(project, capsys, "--check-unapproved")
    changed = {(m["file"], m["function"]) for m in record["mutants"]}
    assert changed == {(SOURCE, "safe_array_get"), (SECOND_SOURCE, "is_null"), (SECOND_SOURCE, "counter_is_null")}
    assert record["functions_not_judged"] == [f"{SOURCE}:3:same", f"{SOURCE}:4:is_null", f"{SOURCE}:8:beyond"]
    assert _strength(project, "--check-unapproved") == 0
    assert f"{strength_command.NOT_JUDGED}: {', '.join(record['functions_not_judged'])}\n" in capsys.readouterr().out


INCLUDED_SOURCE = """#ifndef COUNTER
#define COUNTER
static inline int beyond(unsigned long idx, unsigned long len)
{
    return idx >= len;
}
#endif
"""


def test_a_change_of_a_file_that_a_header_includes_counts_in_every_object(project, needs_clang, monkeypatch, capsys):
    header, source = project / HEADER, project / SOURCE
    header.write_text(f'{header.read_text(encoding="utf-8")}#include "../{SECOND_SOURCE}"\n', encoding="utf-8")
    source.write_text(source.read_text(encoding="utf-8").replace("idx >= len", "beyond(idx, len)"), encoding="utf-8")
    _add_second_source(project, INCLUDED_SOURCE)
    _use_fake_gates(monkeypatch, project, lambda text: PASSING)
    record = _record(project, capsys, "--check-unapproved")
    judged = [(m["file"], m["before"], m["after"]) for m in record["mutants"]]
    assert (SECOND_SOURCE, ">=", ">") in judged and (SOURCE, "SAFE_ARRAY_OK", "0") not in judged
    assert record["unchanged_object"] == 1 and record["functions_not_judged"] == []


NO_CHANGE_TO_JUDGE = """#include "safe_array.h"
struct cell { int value; };
static struct cell pick(const int *arr, size_t idx)
{
    return (struct cell){arr[idx]};
}
#if 0
int absent(int value)
{
    return value + 1;
}
#endif
int (absent)(int value)
{
    return value;
}
int safe_array_get(const int *arr, size_t len, size_t idx, int *out)
{
    if (arr == NULL || out == NULL || idx >= len) {
        return SAFE_ARRAY_ERR_NULL;
    }
    *out = absent(pick(arr, idx).value);
    return SAFE_ARRAY_OK;
}
"""


def test_a_function_of_which_every_change_is_dropped_is_named(project, needs_clang, monkeypatch, capsys):
    (project / SOURCE).write_text(NO_CHANGE_TO_JUDGE, encoding="utf-8")
    _use_fake_gates(monkeypatch, project, lambda text: PASSING)
    record = _record(project, capsys, "--max-mutants", "100")
    assert {m["function"] for m in record["mutants"]} == {"safe_array_get"} and record["not_started"] == 0
    assert record["functions_not_judged"] == [f"{SOURCE}:13:absent", f"{SOURCE}:3:pick"]


def test_a_failed_function_listing_stops_the_run(project, monkeypatch, capsys):
    _use_fake_gates(monkeypatch, project, lambda text: PASSING)
    monkeypatch.setattr(strength.StrengthRun, "_compiled", lambda self, ctx, rel, flags: None)
    assert _strength(project) == EXIT_USAGE
    assert f"{strength.UNLISTED_FUNCTIONS} {SOURCE}" in capsys.readouterr().err


def test_sources_without_a_recognised_function_are_a_usage_error(project, monkeypatch, capsys):
    source = project / SOURCE
    source.write_text(source.read_text(encoding="utf-8").replace("safe_array_get(", "(safe_array_get)("), encoding="utf-8")
    _use_fake_tools(monkeypatch, project, None)
    assert _strength(project) == EXIT_USAGE
    assert strength.NOTHING_TO_CHANGE in capsys.readouterr().err


def test_the_cap_and_the_time_budget_stop_the_run_and_are_reported(project, monkeypatch, capsys):
    _use_fake_tools(monkeypatch, project, _caught_unless_weak("cbmc"))
    capped = _record(project, capsys, "--max-mutants", "3")
    assert len(capped["mutants"]) == 3 and capped["stopped_by"] == "max-mutants"
    assert capped["not_started"] == capped["generated"] - 3 - capped["unchanged_object"]
    late = _record(project, capsys, "--time-budget", "0.000001")
    assert late["mutants"] == [] and late["stopped_by"] == "time-budget" and late["not_started"] == late["generated"]
    assert late["functions_not_judged"] == [f"{SOURCE}:3:safe_array_get"]


@pytest.mark.parametrize("outcome", [FAIL, Outcome.TIMEOUT, Outcome.SKIPPED])
def test_sources_that_do_not_pass_are_refused_without_a_run_record(project, monkeypatch, capsys, outcome):
    tools = _use_fake_tools(monkeypatch, project, None)
    tools.unchanged = {"cbmc": outcome}
    assert _strength(project) == EXIT_USAGE and len(tools.gates) == 1
    assert f"{strength.NOT_PASSING}: [cbmc] {outcome.value}: cbmc" in capsys.readouterr().err
    assert not list(project.rglob("run.json"))


def test_an_unapproved_spec_needs_the_explicit_option(project, monkeypatch, capsys):
    _use_fake_tools(monkeypatch, project, _caught_unless_weak("cbmc"))
    header = project / HEADER
    header.write_text(header.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert _strength(project) == exit_code(Status.SPEC_UNAPPROVED)
    assert _record(project, capsys, "--check-unapproved")["approved"] is False
    assert _strength(project, "--check-unapproved") == 0
    assert "the spec is NOT approved" in capsys.readouterr().out


def test_a_protected_file_edited_during_the_run_stops_it(project, monkeypatch, capsys):
    header = project / HEADER

    def edits_the_header(text: str) -> dict[str, Outcome]:
        header.write_text(header.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        return PASSING

    _use_fake_tools(monkeypatch, project, edits_the_header)
    assert _strength(project) == EXIT_USAGE
    assert strength.PROJECT_CHANGED in capsys.readouterr().err


def test_an_approval_that_changes_during_the_run_stops_it(project, monkeypatch, capsys):
    _use_fake_tools(monkeypatch, project, lambda text: PASSING).approvals = [True, True, False]
    assert _strength(project) == EXIT_USAGE
    assert strength.PROJECT_CHANGED in capsys.readouterr().err


@pytest.mark.parametrize(
    "option",
    [("--max-mutants", "0"), ("--time-budget", "0"), ("--time-budget", "nan"), ("--gates", "sanitizer,wp"), ("--gates", "compile")],
)
def test_unusable_options_are_usage_errors(project, option):
    assert _strength(project, *option) == EXIT_USAGE


def test_a_cpp_spec_is_refused(example_copy, capsys):
    assert _strength(example_copy("cpp_bounds_bug")) == EXIT_USAGE
    assert strength.C_ONLY in capsys.readouterr().err


def _without(path: Path, text: str) -> None:
    before = path.read_text(encoding="utf-8")
    assert before.count(text) == 1
    path.write_text(before.replace(text, ""), encoding="utf-8")


def _latest_run(root: Path, capsys) -> str:
    capsys.readouterr()
    cli.main(["report", "latest", "--project-root", str(root), "--format", "json"])
    return json.loads(capsys.readouterr().out)["run_id"]


def _contents(*trees: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for tree in trees for path in tree.rglob("*") if path.is_file()}


def test_the_real_gates_pass_the_change_that_a_dropped_check_allows(example_copy, needs_toolchain, capsys):
    root = example_copy("safe_array_get")
    _without(root / "harness" / "safe_array_get_harness.c", NULL_ASSERTION)
    _without(root / "spec.yaml", NULL_CASE)
    _approve(root)
    assert cli.main(["verify", str(root / "spec.yaml"), "--gates", "compile"]) == exit_code(Status.UNKNOWN)
    verified = _latest_run(root, capsys)
    trees = (root, Path(os.environ["LEANC_HOME"]))
    before = _contents(*trees)
    record = _record(root, capsys, "--max-mutants", "3")
    assert _with_verdict(record, "survived") == [(6, "SAFE_ARRAY_ERR_NULL", "0")]
    assert {change[0] for change in _with_verdict(record, "caught")} == {5, 8}
    after = _contents(*trees)
    assert {path: after.get(path) for path in before} == before
    assert sorted(path.name for path in after.keys() - before.keys()) == ["leanc.log", "strength.json"]
    assert _latest_run(root, capsys) == verified
    (root / SOURCE).write_text("int broken(", encoding="utf-8")
    assert _strength(root) == EXIT_USAGE and _latest_run(root, capsys) == verified
