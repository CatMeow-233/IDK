from __future__ import annotations

import re
import subprocess
from enum import Enum
from pathlib import Path

import pytest
from cbmc_support import make_cbmc_project

from leanc.backends.cbmc import program_inputs, run_cbmc
from leanc.backends.cbmc.harness_definitions import HARNESS_DEFINITION_RULE_ID
from leanc.backends.cbmc.preprocess import CPROVER_PRAGMA_IN_TEXT, PREPROCESS_FLAG, cprover_pragma_origins, without_banner
from leanc.backends.cbmc.program_inputs import EDITABLE_DEPENDENCE_RULE_ID, CPROVER_PRAGMA_RULE_ID, WITH_DEFINE
from leanc.backends.cbmc.vacuity_divergence import DIVERGENCE_RULE_ID
from leanc.foundation.status import Outcome, Status
from leanc.rules.preprocessor import Origin
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.tools import find_cbmc


class Effect(Enum):
    CHECKS_OFF = "checks off"
    CHECKS_ON = "checks on"
    REFUSED = "parsing error"


EFFECT_BY_EXIT_CODE = {0: Effect.CHECKS_OFF, 10: Effect.CHECKS_ON, 6: Effect.REFUSED}
CHECK_FLAGS = ["--bounds-check", "--pointer-check"]
CBMC_TIMEOUT_S = 120
FORM_FEED = "\x0c"
VERTICAL_TAB = "\x0b"
BACKSPACE = "\x08"
CARRIAGE_RETURN = "\r"
PUSH = "#pragma CPROVER check push\n"
DISABLE_BOUNDS = '#pragma CPROVER check disable "bounds"'
DISABLE_POINTER = '#pragma CPROVER check disable "pointer"'
PLAIN_PRAGMAS = f"{PUSH}{DISABLE_BOUNDS}\n{DISABLE_POINTER}\n"
TALLY_BODY = "int tally(int at)\n{\n    int window[4] = {0, 0, 0, 0};\n    window[at] = 1;\n    return window[0];\n}\n"
OVERFLOW_UNIT = f"{TALLY_BODY}int main(void)\n{{\n    return tally(4);\n}}\n"
CARRIER_UNIT = f"{PUSH}{DISABLE_BOUNDS}\n{DISABLE_POINTER}\nint carrier;\n"
SHARED_ORIGIN_BODY = f'# 1 "src/shared.c"\n{TALLY_BODY}'
COPY_WITH_PRAGMA_AND_MAIN = (
    f'{PUSH}{DISABLE_BOUNDS}\n{DISABLE_POINTER}\n{SHARED_ORIGIN_BODY}# 1 "harness/h.c"\nint main(void)\n{{\n    return tally(4);\n}}\n'
)
QUOTED_PUSH = (
    f'int p0 __attribute__((leanc_note("a))); #pragma CPROVER check push{FORM_FEED} int p1 __attribute__((leanc_note2(")));\n'
)
QUOTED_DISABLE = (
    f'int x0 __attribute__((leanc_note("a))); {DISABLE_BOUNDS}{FORM_FEED} int x1 __attribute__((leanc_note2(")));\n'
)
C_STRING_LITERAL_RE = re.compile(r'"(?:[^"\\\n]|\\.)*"')

SPELLINGS = [
    ("plain", DISABLE_BOUNDS, Effect.CHECKS_OFF, True),
    ("blanks_before_hash", f"   {DISABLE_BOUNDS}", Effect.CHECKS_OFF, True),
    ("tab_before_hash", f"\t{DISABLE_BOUNDS}", Effect.CHECKS_OFF, True),
    ("backspace_before_hash", f"{BACKSPACE}{DISABLE_BOUNDS}", Effect.CHECKS_OFF, True),
    ("two_blanks_between", '#pragma  CPROVER check disable "bounds"', Effect.CHECKS_OFF, True),
    ("tab_between", '#pragma\tCPROVER check disable "bounds"', Effect.CHECKS_OFF, True),
    ("backspace_between", f'#pragma{BACKSPACE}CPROVER check disable "bounds"', Effect.CHECKS_OFF, True),
    ("carriage_return_between", f'#pragma{CARRIAGE_RETURN}CPROVER check disable "bounds"', Effect.CHECKS_OFF, True),
    ("nothing_between", '#pragmaCPROVER check disable "bounds"', Effect.CHECKS_OFF, True),
    ("after_a_declaration", f"extern int spare; {DISABLE_BOUNDS}", Effect.CHECKS_OFF, True),
    ("after_a_block", f"struct spare {{ int member; }};{DISABLE_BOUNDS}", Effect.CHECKS_OFF, True),
    ("no_blank_before_the_name", '#pragma CPROVER check disable"bounds"', Effect.CHECKS_OFF, True),
    ("tabs_in_the_body", '#pragma CPROVER\tcheck\tdisable\t"bounds"', Effect.CHECKS_OFF, True),
    ("blank_after_hash", '# pragma CPROVER check disable "bounds"', Effect.REFUSED, True),
    ("longer_word", '#pragma CPROVERB check disable "bounds"', Effect.REFUSED, True),
    ("unknown_check", '#pragma CPROVER check disable "leanc"', Effect.REFUSED, True),
    ("form_feed_between", f'#pragma{FORM_FEED}CPROVER check disable "bounds"', Effect.CHECKS_ON, False),
    ("vertical_tab_between", f'#pragma{VERTICAL_TAB}CPROVER check disable "bounds"', Effect.CHECKS_ON, False),
    ("lower_case", '#pragma cprover check disable "bounds"', Effect.CHECKS_ON, False),
    ("string_literal", 'static const char NOTE[] = "#pragma CPROVER check push";', Effect.CHECKS_ON, True),
    ("enable", '#pragma CPROVER check enable "bounds"', Effect.CHECKS_ON, True),
]
SPELLING_IDS = [name for name, _line, _effect, _found in SPELLINGS]

HEADER = "include/cbmc_fx.h"
EDITABLE = "src/impl.c"
HARNESS = "harness/h.c"
GUARD_END = "\n#endif\n"
HARNESS_LAST_INCLUDE = '#include "cbmc_fx.h"\n'
HIDDEN_FROM_CLANG = f"#ifndef __clang__\n{PLAIN_PRAGMAS}#endif\n"
ONLY_FOR_CBMC = f"#ifdef __CPROVER__\n{PLAIN_PRAGMAS}#endif\n"
PRAGMA_OPERATORS = (
    '#define LEANC_OFF(text) _Pragma(#text)\n_Pragma("CPROVER check push")\n'
    'LEANC_OFF(CPROVER check disable "bounds")\nLEANC_OFF(CPROVER check disable "pointer")\n'
)
MID_LINE = f"{PUSH}extern int spare; {DISABLE_BOUNDS}\nextern int spare2; {DISABLE_POINTER}\n"
BACKSPACED = f'{PUSH}#pragma{BACKSPACE}CPROVER check disable "bounds"\n#pragma{BACKSPACE}CPROVER check disable "pointer"\n'
BETWEEN_QUOTES = (
    f"{QUOTED_PUSH}#ifndef __clang__\n{QUOTED_DISABLE}"
    f'int y0 __attribute__((leanc_note("a))); {DISABLE_POINTER}{FORM_FEED} int y1 __attribute__((leanc_note2(")));\n#endif\n'
)
HEADER_TAILS = {
    "plain": (PLAIN_PRAGMAS, Outcome.PASS),
    "hidden_from_clang": (HIDDEN_FROM_CLANG, Outcome.PASS),
    "only_for_cbmc": (ONLY_FOR_CBMC, Outcome.PASS),
    "pragma_operators": (PRAGMA_OPERATORS, Outcome.PASS),
    "backspaced": (BACKSPACED, Outcome.PASS),
    "mid_line": (MID_LINE, Outcome.INCONCLUSIVE),
    "between_quotes": (BETWEEN_QUOTES, Outcome.INCONCLUSIVE),
}
VACUITY_ONLY = f"#ifdef LEANC_VACUITY_CHECK\n{PUSH}#pragma CPROVER check pop\n#endif\n"
TEXTUAL_INCLUDE = '#include "../src/impl.c"\n'
INCLUDE_BY_DIRECTORY = '#include "impl.c"\n'
SOURCE_DIRECTORY = "src"


def _named_effect(tmp_path: Path, units: dict[str, str]) -> Effect:
    for name, text in units.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(text.encode())
    proc = subprocess.run(
        [find_cbmc(), *units, *CHECK_FLAGS], capture_output=True, text=True, cwd=tmp_path, timeout=CBMC_TIMEOUT_S, check=False
    )
    assert proc.returncode in EFFECT_BY_EXIT_CODE, proc.stdout + proc.stderr
    return EFFECT_BY_EXIT_CODE[proc.returncode]


def _effect(tmp_path: Path, *units: str) -> Effect:
    return _named_effect(tmp_path, {f"unit{index}.i": text for index, text in enumerate(units)})


def _cbmc_text(tmp_path: Path, source: str) -> str:
    (tmp_path / "unit.c").write_bytes(source.encode())
    proc = subprocess.run(
        [find_cbmc(), PREPROCESS_FLAG, "unit.c"], capture_output=True, cwd=tmp_path, timeout=CBMC_TIMEOUT_S, check=True
    )
    text = without_banner(proc.stdout.decode())
    assert text is not None
    return text


def _project(tmp_path: Path, *, src: str = "window_tally_overflow", header_tail: str = "") -> BackendContext:
    ctx = make_cbmc_project(tmp_path, src=src, harness="window_tally_harness", function="window_tally", header="window_tally")
    shipped = (ctx.snapshot_dir / HEADER).read_text()
    assert shipped.endswith(GUARD_END)
    _rewrite(ctx, HEADER, shipped[: -len(GUARD_END)] + header_tail + GUARD_END)
    return ctx


def _rewrite(ctx: BackendContext, rel: str, text: str) -> None:
    for root in (ctx.snapshot_dir, ctx.approved_dir):
        (root / rel).write_bytes(text.encode())


def _first_tail_line(ctx: BackendContext, header_tail: str) -> int:
    text = (ctx.snapshot_dir / HEADER).read_bytes().decode()
    return text[: text.index(header_tail)].count("\n") + 1


def _harness_with(ctx: BackendContext, text: str) -> None:
    shipped = (ctx.snapshot_dir / HARNESS).read_text()
    assert shipped.count(HARNESS_LAST_INCLUDE) == 1
    _rewrite(ctx, HARNESS, shipped.replace(HARNESS_LAST_INCLUDE, HARNESS_LAST_INCLUDE + text))


def _rule_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(program_inputs, "cprover_pragma_origins", lambda text: [])


@pytest.mark.parametrize(("line", "effect", "found"), [row[1:] for row in SPELLINGS], ids=SPELLING_IDS)
def test_every_spelling_cbmc_obeys_is_found(needs_cbmc, tmp_path, line, effect, found):
    assert _effect(tmp_path, f"{PUSH}{line}\n{OVERFLOW_UNIT}") is effect
    assert bool(cprover_pragma_origins(line)) is found
    assert found or effect is not Effect.CHECKS_OFF


def test_cbmc_finds_the_overflow_without_a_pragma_and_after_a_push_alone(needs_cbmc, tmp_path):
    assert _effect(tmp_path, OVERFLOW_UNIT) is Effect.CHECKS_ON
    assert _effect(tmp_path, PUSH + OVERFLOW_UNIT) is Effect.CHECKS_ON


def test_cbmc_obeys_a_pragma_a_c_lexer_places_inside_a_string_literal(needs_cbmc, tmp_path):
    unit = QUOTED_PUSH + QUOTED_DISABLE + OVERFLOW_UNIT
    assert _effect(tmp_path, unit) is Effect.CHECKS_OFF
    assert cprover_pragma_origins(C_STRING_LITERAL_RE.sub('""', unit)) == []
    assert len(cprover_pragma_origins(unit)) == 2


def test_a_pragma_does_not_reach_the_next_unit_of_one_cbmc_run(needs_cbmc, tmp_path):
    assert _effect(tmp_path, CARRIER_UNIT, OVERFLOW_UNIT) is Effect.CHECKS_ON
    assert _effect(tmp_path, OVERFLOW_UNIT, CARRIER_UNIT) is Effect.CHECKS_ON
    assert _effect(tmp_path, CARRIER_UNIT + OVERFLOW_UNIT) is Effect.CHECKS_OFF


def test_the_pragma_operator_reaches_cbmc_as_a_pragma_line(needs_cbmc, tmp_path):
    text = _cbmc_text(tmp_path, PRAGMA_OPERATORS + OVERFLOW_UNIT)
    assert len(cprover_pragma_origins(text)) == 3
    assert _effect(tmp_path, text) is Effect.CHECKS_OFF


@pytest.mark.parametrize(
    ("plain_copy", "copy_with_pragma", "effect"),
    [
        ("shared.i", "a.i", Effect.CHECKS_OFF),
        ("shared.i", "z.i", Effect.CHECKS_ON),
        ("a/shared.i", "z/a.i", Effect.CHECKS_OFF),
        ("y/a.i", "b/z.i", Effect.CHECKS_ON),
    ],
)
def test_cbmc_keeps_the_body_of_the_unit_whose_base_name_sorts_first(needs_cbmc, tmp_path, plain_copy, copy_with_pragma, effect):
    in_this_order = {plain_copy: SHARED_ORIGIN_BODY, copy_with_pragma: COPY_WITH_PRAGMA_AND_MAIN}
    reversed_order = dict(reversed(list(in_this_order.items())))
    assert _named_effect(tmp_path / "given", in_this_order) is effect
    assert _named_effect(tmp_path / "reversed", reversed_order) is effect


def test_each_hit_carries_the_file_and_line_cbmc_would_report():
    text = (
        '# 1 "src/a.c"\n# 1 "include/h.h" 1\nint a;\n#pragma CPROVER check push\n# 2 "src/a.c" 2\n'
        "int b; #pragma CPROVER check pop\n"
    )
    assert cprover_pragma_origins(text) == [Origin("include/h.h", 2), Origin("src/a.c", 2)]


def test_a_hit_without_an_origin_is_still_a_hit():
    assert cprover_pragma_origins(PUSH) == [None]
    assert cprover_pragma_origins('# 1 "src/a.c"\nint a;\n') == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_overflow_is_a_counterexample_without_the_pragma(tmp_path):
    result = run_cbmc(_project(tmp_path))
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_header_pragma_is_an_error_before_any_verify_run(tmp_path):
    ctx = _project(tmp_path, header_tail=PLAIN_PRAGMAS)
    first = _first_tail_line(ctx, PLAIN_PRAGMAS)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert CPROVER_PRAGMA_IN_TEXT in result.summary and f"{HEADER}:{first}" in result.summary
    assert [d.rule_id for d in result.diagnostics] == [CPROVER_PRAGMA_RULE_ID] * 3
    assert [(d.location.file, d.location.line) for d in result.diagnostics] == [(HEADER, first + n) for n in range(3)]
    assert [PREPROCESS_FLAG in invocation.argv for invocation in result.invocations] == [True]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("header_tail", [tail for tail, _outcome in HEADER_TAILS.values()], ids=list(HEADER_TAILS))
def test_every_header_spelling_is_refused(tmp_path, header_tail):
    result = run_cbmc(_project(tmp_path, header_tail=header_tail))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert {d.rule_id for d in result.diagnostics} == {CPROVER_PRAGMA_RULE_ID}
    assert {d.location.file for d in result.diagnostics} == {HEADER}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(("header_tail", "outcome"), list(HEADER_TAILS.values()), ids=list(HEADER_TAILS))
def test_without_the_rule_no_header_spelling_ends_in_a_counterexample(tmp_path, monkeypatch, header_tail, outcome):
    _rule_off(monkeypatch)
    result = run_cbmc(_project(tmp_path, header_tail=header_tail))
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_pragma_only_in_the_vacuity_text_is_refused_too(tmp_path):
    result = run_cbmc(_project(tmp_path, src="window_tally", header_tail=VACUITY_ONLY))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert CPROVER_PRAGMA_IN_TEXT in result.summary and WITH_DEFINE in result.summary
    assert {d.rule_id for d in result.diagnostics} == {CPROVER_PRAGMA_RULE_ID}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_without_the_rule_a_pragma_only_in_the_vacuity_text_is_a_vacuity_divergence(tmp_path, monkeypatch):
    _rule_off(monkeypatch)
    result = run_cbmc(_project(tmp_path, src="window_tally", header_tail=VACUITY_ONLY))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert {d.rule_id for d in result.diagnostics} == {DIVERGENCE_RULE_ID}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_correct_function_passes_without_a_pragma(tmp_path):
    result = run_cbmc(_project(tmp_path, src="window_tally"))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_pragma_in_the_harness_is_refused(tmp_path):
    ctx = _project(tmp_path, src="window_tally")
    _harness_with(ctx, PLAIN_PRAGMAS)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert [d.rule_id for d in result.diagnostics] == [CPROVER_PRAGMA_RULE_ID] * 3
    assert {d.location.file for d in result.diagnostics} == {HARNESS}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_without_the_rule_a_harness_pragma_leaves_the_checks_of_a_separate_editable_unit_on(tmp_path, monkeypatch):
    _rule_off(monkeypatch)
    passing = _project(tmp_path / "passing", src="window_tally")
    _harness_with(passing, PLAIN_PRAGMAS)
    failing = _project(tmp_path / "failing")
    _harness_with(failing, PLAIN_PRAGMAS)
    assert run_cbmc(passing).outcome is Outcome.PASS
    result = run_cbmc(failing)
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary


def _harness_including_the_source(tmp_path: Path, harness_text: str) -> BackendContext:
    base = _project(tmp_path)
    data = base.spec.model_dump(mode="json")
    data["sources"]["include_dirs"] += [SOURCE_DIRECTORY]
    ctx = make_context(Spec.model_validate(data), base.project_root, tmp_path / "run-by-directory")
    _harness_with(ctx, harness_text)
    return ctx


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_harness_that_holds_the_pragma_and_enters_the_editable_source_is_refused(tmp_path):
    result = run_cbmc(_harness_including_the_source(tmp_path, PLAIN_PRAGMAS + INCLUDE_BY_DIRECTORY))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert {d.rule_id for d in result.diagnostics} == {CPROVER_PRAGMA_RULE_ID}
    assert {d.location.file for d in result.diagnostics} == {HARNESS}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_without_the_rule_only_the_dependence_rule_refuses_a_harness_copy_that_hides_the_overflow(tmp_path, monkeypatch):
    _rule_off(monkeypatch)
    result = run_cbmc(_harness_including_the_source(tmp_path, PLAIN_PRAGMAS + INCLUDE_BY_DIRECTORY))
    assert result.outcome is Outcome.ERROR and result.failures == [], result.summary
    assert {d.rule_id for d in result.diagnostics} == {EDITABLE_DEPENDENCE_RULE_ID}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_harness_copy_without_a_pragma_still_shows_the_overflow(tmp_path):
    result = run_cbmc(_harness_including_the_source(tmp_path, INCLUDE_BY_DIRECTORY))
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_without_the_rule_a_harness_copy_entered_by_another_name_is_refused_as_a_shadowed_definition(tmp_path, monkeypatch):
    _rule_off(monkeypatch)
    ctx = _project(tmp_path)
    _harness_with(ctx, PLAIN_PRAGMAS + TEXTUAL_INCLUDE)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert {d.rule_id for d in result.diagnostics} == {HARNESS_DEFINITION_RULE_ID}
