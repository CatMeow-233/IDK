from __future__ import annotations

import string
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest
from cbmc_support import _fake_tools, make_cbmc_project

from leanc.backends.cbmc import program_inputs, run_cbmc
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.preprocess import PREPROCESS_FLAG, without_banner
from leanc.backends.cbmc.program_inputs import preprocessed_harness
from leanc.backends.cbmc.shell_text import (
    SHELL_TEXT_CONSEQUENCE,
    SHELL_TEXT_RULE_ID,
    shell_text_arguments,
    shell_text_problem,
)
from leanc.backends.inductive.preprocess import UnitRole, preprocess_unit
from leanc.backends.inductive.problems import BuildProblem
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.run_ahead import RunAhead
from leanc.foundation.status import Outcome, Status
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.tools import find_cbmc, find_clang

CBMC = "/opt/cbmc/bin/cbmc"
WORD_CHARACTERS = string.ascii_letters + string.digits + "_"
PLAIN_PUNCTUATION = "%+,-./:=@"
PLAIN_ONLY_INSIDE = " ~"
PLAIN_ASCII = frozenset(WORD_CHARACTERS + PLAIN_PUNCTUATION + PLAIN_ONLY_INSIDE)
ALL_ASCII = [chr(code) for code in range(128)]
REFUSED_OUTSIDE_ASCII = [
    "\x85", "\xa0", "\u2028", "\u2029", "\u3000", "\u200b", "\u200d", "\ufeff", "\u2019", "\u201c", "\u2024",
    "\uff08", "\uff1b", "\uff04", "\u037e", "\u20ac", "\u2215", "\ue000", "\udcff",
]
NAMES_IN_OTHER_SCRIPTS = [
    "\u7a0b\u5f0f/\u8cc7\u6599",
    "caf\u00e9",
    "cafe\u0301",
    "\u0939\u093f\u0928\u094d\u0926\u0940",
    "\u0e1c\u0e39\u0e49\u0e43\u0e0a\u0e49",
    "\u0645\u0644\u0641",
    "\u0be8\u0bbf\u0bb0\u0bb2\u0bcd",
]
PREPROCESS_TIMEOUT_S = 60
PROBE_LINE = "LEANC_PROBE"
HONEST_PARENTHESES = "LIMIT=(4 * 2)"
HONEST_REFUSED = [HONEST_PARENTHESES, "SQUARE(x)=((x) * (x))", "AREA=2*3"]
HONEST_ACCEPTED = ["WIDTH=4", "NDEBUG", "API=", "NEG=-1", "MASK=0xffu", "ALL=~0u", "REAL=1.5e3", "UINT=unsigned long", "-DBAR", "字=4"]
HONEST_USES = {"LIMIT=(4 * 2)": "LIMIT", "SQUARE(x)=((x) * (x))": "SQUARE(3)", "AREA=2*3": "AREA", "ALL=~0u": "ALL", "MASK=0xffu": "MASK"}
DEFINES_THE_SOURCE_NEEDS = ["UINT=unsigned long", "ALL=~0u"]
FLAG_THE_SOURCE_NEEDS = "-DWIDTH=4"
READS_THE_ACCEPTED_DEFINES = '_Static_assert(WIDTH == 4 && sizeof(UINT) == 8 && ALL == 4294967295u, "defines");\n'
READS_THE_PARENTHESES = '_Static_assert(LIMIT == 8, "limit");\n'
SHELL_PATH = "harness/h(1).c"
SHELL_DEFINE = "WIDTH=(4)"


def _project(tmp_path: Path, **compile_options: list[str]) -> BackendContext:
    return make_cbmc_project(tmp_path, src="add", harness="add_harness", function="add", **compile_options)


def _correct_project(tmp_path: Path, added_source: str, **compile_options: list[str]) -> BackendContext:
    ctx = make_cbmc_project(
        tmp_path, src="window_tally", harness="window_tally_harness", header="window_tally", function="window_tally", **compile_options
    )
    source = ctx.snapshot_dir / "src" / "impl.c"
    source.write_text(source.read_text() + added_source)
    return ctx


def _with_sources(tmp_path: Path, **changes: list[str]) -> BackendContext:
    base = _project(tmp_path)
    data = base.spec.model_dump(mode="json")
    data["sources"].update(changes)
    for directory in data["sources"]["include_dirs"]:
        (base.project_root / directory).mkdir(parents=True, exist_ok=True)
    for source in data["sources"]["editable"]:
        path = base.project_root / source
        path.write_bytes((base.project_root / "src" / "impl.c").read_bytes())
    return make_context(Spec.model_validate(data), base.project_root, tmp_path / "run-changed")


def _with_harness(tmp_path: Path, harness: str) -> BackendContext:
    base = _project(tmp_path)
    data = base.spec.model_dump(mode="json")
    (base.project_root / harness).write_bytes((base.project_root / data["verification"]["harness"]).read_bytes())
    data["verification"]["harness"] = harness
    return make_context(Spec.model_validate(data), base.project_root, tmp_path / "run-harness")


def _refused_before_any_run(ctx: BackendContext, argument: str) -> None:
    _fake_tools(ctx, CBMC)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert SHELL_TEXT_CONSEQUENCE in result.summary and repr(argument) in result.summary
    assert [d.rule_id for d in result.diagnostics] == [SHELL_TEXT_RULE_ID]
    assert result.invocations == []


def test_a_refused_argument_starts_no_run_ahead(tmp_path, monkeypatch):
    ctx = _project(tmp_path, compile_defines=[SHELL_DEFINE])
    ctx.pool = RunAhead(jobs=4, memory_mb=1 << 20)
    started: list[tuple[str, ...]] = []
    monkeypatch.setattr(RunAhead, "start", lambda _, command, *follow: started.append(command.argv))
    _refused_before_any_run(ctx, f"-D{SHELL_DEFINE}")
    assert started == []


@pytest.mark.parametrize("character", ALL_ASCII, ids=[f"{ord(c):02x}" for c in ALL_ASCII])
def test_exactly_the_plain_ascii_characters_are_accepted_inside_an_argument(character):
    argument = f"-DX=a{character}b"
    assert (shell_text_arguments([argument]) == []) is (character in PLAIN_ASCII)
    assert (shell_text_arguments([f"-DX=a{character}"]) == []) is (character in PLAIN_ASCII)


@pytest.mark.parametrize("character", ALL_ASCII, ids=[f"{ord(c):02x}" for c in ALL_ASCII])
def test_a_blank_or_a_tilde_does_not_start_an_argument(character):
    starts_plain = character in PLAIN_ASCII and character not in PLAIN_ONLY_INSIDE
    assert (shell_text_arguments([f"{character}x"]) == []) is starts_plain


@pytest.mark.parametrize("character", REFUSED_OUTSIDE_ASCII, ids=[f"{ord(c):04x}" for c in REFUSED_OUTSIDE_ASCII])
def test_blanks_punctuation_and_symbols_outside_ascii_are_refused(character):
    assert shell_text_arguments([f"-DX=a{character}b"]) == [f"-DX=a{character}b"]


@pytest.mark.parametrize("name", NAMES_IN_OTHER_SCRIPTS, ids=ascii)
def test_directory_names_in_other_scripts_are_accepted(name):
    assert shell_text_arguments([f"-I{name}", f"{name}/a.c"]) == []


def test_every_character_outside_ascii_is_judged_by_its_category():
    accepted = {chr(code) for code in range(128, sys.maxunicode + 1) if not shell_text_arguments([chr(code)])}
    assert {unicodedata.category(character)[0] for character in accepted} == {"L", "M", "N"}
    refused = {chr(code) for code in range(128, sys.maxunicode + 1)} - accepted
    assert {unicodedata.category(character)[0] for character in refused} == {"C", "P", "S", "Z"}


def test_an_empty_argument_is_refused_and_the_tool_itself_is_not_judged():
    assert shell_text_problem([CBMC, ""]) is not None
    assert shell_text_problem(["/opt/my (tools)/cbmc", PREPROCESS_FLAG, "src/a.c"]) is None


def test_the_message_lists_the_first_arguments_and_counts_the_rest():
    problem = shell_text_problem([CBMC, "-DA=(1)", "-DOK=1", "-DB=(1)", "-DC=(1)", "-DD=(1)"])
    assert problem is not None
    assert "cannot be given '-DA=(1)', '-DB=(1)', '-DC=(1)' (+1 more): " in problem and "-DOK" not in problem


@pytest.mark.parametrize("define", HONEST_ACCEPTED)
def test_ordinary_defines_are_accepted(define):
    assert shell_text_arguments([define if define.startswith("-D") else f"-D{define}"]) == []


@pytest.mark.parametrize("define", HONEST_REFUSED)
def test_defines_with_shell_characters_are_the_honest_cost(define):
    assert shell_text_arguments([f"-D{define}"]) == [f"-D{define}"]


@pytest.mark.parametrize(
    ("compile_options", "argument"),
    [
        ({"compile_defines": [SHELL_DEFINE]}, f"-D{SHELL_DEFINE}"),
        ({"compile_flags": [f"-D{SHELL_DEFINE}"]}, f"-D{SHELL_DEFINE}"),
        ({"compile_flags": [f"--define-macro={SHELL_DEFINE}"]}, f"-D{SHELL_DEFINE}"),
        ({"compile_flags": ["-Iextra(1)"]}, "-Iextra(1)"),
        ({"compile_defines": ["WIDTH=1\n2"]}, "-DWIDTH=1\n2"),
    ],
    ids=["defines", "flag", "long_flag", "include_flag", "line_break"],
)
def test_the_cbmc_gate_refuses_every_option_route_before_cbmc_runs(tmp_path, compile_options, argument):
    _refused_before_any_run(_project(tmp_path, **compile_options), argument)


def test_the_cbmc_gate_refuses_an_include_directory_and_a_source_path(tmp_path):
    include = _with_sources(tmp_path / "include", include_dirs=["include", "extra(1)"])
    _refused_before_any_run(include, "-Iextra(1)")
    source = _with_sources(tmp_path / "source", editable=["src/impl(1).c"])
    _refused_before_any_run(source, "src/impl(1).c")


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_cbmc_gate_refuses_a_harness_path_that_holds_shell_text(tmp_path):
    result = run_cbmc(_with_harness(tmp_path, SHELL_PATH))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert SHELL_TEXT_CONSEQUENCE in result.summary and repr(SHELL_PATH) in result.summary
    assert [d.rule_id for d in result.diagnostics] == [SHELL_TEXT_RULE_ID]


def test_the_spec_review_does_not_run_cbmc_either(tmp_path):
    ctx = _project(tmp_path, compile_defines=[SHELL_DEFINE])
    _fake_tools(ctx, CBMC)
    invocations: list = []
    problem = preprocessed_harness(ctx, cbmc_limits(ctx), invocations)
    assert isinstance(problem, ToolProblem) and problem.outcome is Outcome.ERROR
    assert SHELL_TEXT_CONSEQUENCE in problem.summary and invocations == []


@pytest.mark.parametrize("role", list(UnitRole))
@pytest.mark.parametrize("vacuity", [False, True])
@pytest.mark.parametrize(
    ("compile_options", "source", "argument"),
    [
        ({"compile_defines": [SHELL_DEFINE]}, "harness/h.c", f"-D{SHELL_DEFINE}"),
        ({"compile_flags": ["-Iextra(1)"]}, "harness/h.c", "-Iextra(1)"),
        ({}, SHELL_PATH, SHELL_PATH),
    ],
    ids=["define", "include", "path"],
)
def test_the_inductive_gate_refuses_the_same_arguments_before_cbmc_runs(tmp_path, role, vacuity, compile_options, source, argument):
    ctx = _project(tmp_path, **compile_options)
    _fake_tools(ctx, CBMC)
    steps = ToolSteps.start(ctx)
    problem = preprocess_unit(steps, role, source, vacuity=vacuity)
    assert isinstance(problem, BuildProblem) and problem.outcome is Outcome.ERROR
    assert SHELL_TEXT_CONSEQUENCE in problem.summary and f"cannot be given {argument!r}: " in problem.summary
    assert [found.rule_id for found in problem.diagnostics] == [SHELL_TEXT_RULE_ID]
    assert steps.invocations == [] and steps.argv == {}


def _probe_line(argv: list[str], directory: Path) -> str:
    done = subprocess.run(argv, cwd=directory, capture_output=True, text=True, timeout=PREPROCESS_TIMEOUT_S, check=True)
    text = without_banner(done.stdout) or done.stdout
    return "".join([line for line in text.splitlines() if line.strip()][-1].split())


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_and_clang_read_every_accepted_character_the_same(tmp_path):
    (tmp_path / "probe.c").write_text(f"int before;\n{PROBE_LINE}\n", encoding="utf-8")
    differing = []
    for character in sorted(PLAIN_ASCII):
        define = f"-D{PROBE_LINE}=a{character}b"
        assert shell_text_arguments([define]) == []
        read_by_cbmc = _probe_line([find_cbmc(), PREPROCESS_FLAG, define, "probe.c"], tmp_path)
        read_by_clang = _probe_line([find_clang(), "-E", define, "probe.c"], tmp_path)
        if read_by_cbmc != read_by_clang or read_by_clang != f"a{character}b".replace(" ", ""):
            differing.append((character, read_by_cbmc, read_by_clang))
    assert differing == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("define", list(HONEST_USES), ids=[define.split("=")[0] for define in HONEST_USES])
def test_cbmc_and_clang_read_the_documented_values_the_same(tmp_path, define):
    (tmp_path / "probe.c").write_text(f"int before;\n{HONEST_USES[define]}\n")
    read_by_cbmc = _probe_line([find_cbmc(), PREPROCESS_FLAG, f"-D{define}", "probe.c"], tmp_path)
    read_by_clang = _probe_line([find_clang(), "-E", f"-D{define}", "probe.c"], tmp_path)
    assert read_by_cbmc == read_by_clang != HONEST_USES[define].replace(" ", "")


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_accepted_defines_reach_cbmc_and_verify(tmp_path):
    ctx = _correct_project(
        tmp_path, READS_THE_ACCEPTED_DEFINES, compile_defines=DEFINES_THE_SOURCE_NEEDS, compile_flags=[FLAG_THE_SOURCE_NEEDS]
    )
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_without_the_rule_the_honest_define_passes(tmp_path, monkeypatch):
    refused = run_cbmc(_correct_project(tmp_path / "refused", READS_THE_PARENTHESES, compile_defines=[HONEST_PARENTHESES]))
    assert refused.outcome is Outcome.ERROR and SHELL_TEXT_CONSEQUENCE in refused.summary
    monkeypatch.setattr(program_inputs, "shell_text_problem", lambda argv: None)
    passed = run_cbmc(_correct_project(tmp_path / "passed", READS_THE_PARENTHESES, compile_defines=[HONEST_PARENTHESES]))
    assert passed.outcome is Outcome.PASS, passed.summary
