from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from cprover_support import measured_toolchain
from front_end_words_support import HARNESS, HEADER, window_context
from inductive_build_support import INDUCTIVE_HARNESS, tally_context
from inductive_gate_support import SYNTAX_TREE_LABEL, codes, load_gate_recording, replay_gate
from inductive_replay_support import from_placeholders, mutated

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.evaluation_order import EVALUATION_ORDER_DETAIL, EVALUATION_ORDER_RULE_ID
from leanc.backends.cbmc.operand_conversions import NO_OPERAND_AGREEMENT
from leanc.backends.cbmc.preprocess import without_banner
from leanc.backends.cbmc.program_inputs import WHOLE_PROGRAM_FILE
from leanc.backends.inductive import run_inductive
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.rules.evaluation_order import STORED_BY_MEMBER, UNFIXED_ORDER
from leanc.rules.inserted_checks import OPEN_ORDER
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context
from leanc.toolchain.tools import find_clang

SOURCE = "src/w.c"
BOUNDED_HARNESS = "harness/bounded.c"
UNBOUNDED_HARNESS = "harness/unbounded.c"
CONTRACTS = "inductive/loops.json"
SIGNATURE = "unsigned w_last(const unsigned char *table, size_t count)"
HEADER_TEXT = f"#ifndef W_H\n#define W_H\n#include <stddef.h>\n{SIGNATURE};\n#endif\n"
TRIMMING = (
    '#include "w.h"\nstatic size_t w_trim(const unsigned char *table, size_t *count)\n{\n'
    "    if (table[*count - 1] == 0) {\n        *count -= 1;\n        return 0;\n    }\n    return 1;\n}\n"
    + SIGNATURE + "\n{\n"
)
IN_ONE_EXPRESSION = TRIMMING + "    return table[count - w_trim(table, &count)];\n}\n"
IN_TWO_STATEMENTS = TRIMMING + "    size_t kept = w_trim(table, &count);\n    return table[count - kept];\n}\n"
LINE_OF_THE_EXPRESSION = TRIMMING.count("\n") + 1
WINDOW_IN_MEMBERS = (
    '#include "w.h"\nstruct window {\n    size_t end;\n    size_t back;\n};\n' + SIGNATURE + "\n{\n"
    "    struct window w = {.end = table[count - 1] == 0 ? 0 : count, .back = 0};\n"
)
IN_ONE_LITERAL = WINDOW_IN_MEMBERS + (
    "    w = (struct window){.end = count, .back = w.end == 0 ? 0 : 1};\n    return table[w.end - w.back];\n}\n"
)
LINE_OF_THE_LITERAL = WINDOW_IN_MEMBERS.count("\n") + 1
PUTTING = '#include "w.h"\nstruct log {\n    size_t used;\n    unsigned char bytes[2];\n};\nstatic void put(struct log *log, const unsigned char *data)\n{\n'
APPENDED = (
    PUTTING + "    log->bytes[log->used++] = *data;\n}\n" + SIGNATURE + "\n{\n    struct log log = {.used = count > 1};\n"
    "    put(&log, {data});\n    return log.bytes[1];\n}\n"
)
LINE_OF_THE_STORE = PUTTING.count("\n") + 1
FROM_THE_TABLE, FROM_THE_COUNTER = (APPENDED.replace("{data}", data) for data in ("table", "(const unsigned char *)&log.used"))
CHECKED_CALL = (
    '    unsigned last = w_last(table, count);\n    LEANC_REACH("called");\n    assert(last <= 255);\n    return 0;\n}\n'
)
HARNESS_START = (
    '#include <assert.h>\n#include <stdlib.h>\n#include "leanc.h"\n#include "w.h"\nint main(void)\n{\n'
    "    size_t count = nondet_size_t();\n"
)
BOUNDED_TEXT = HARNESS_START + "    LEANC_ASSUME(count >= 2 && count <= 4);\n    unsigned char table[4];\n" + CHECKED_CALL
UNBOUNDED_TEXT = (
    HARNESS_START + "    LEANC_ASSUME(count >= 2 && count <= ((size_t)1 << 40));\n    unsigned char *table = malloc(count);\n"
    "    LEANC_ASSUME(table != NULL);\n" + CHECKED_CALL
)
BYTE_AFTER_THE_WINDOW = 77
NATIVE_CALL = (
    '#include "w.h"\nint main(void)\n{\n'
    f"    static const unsigned char table[5] = {{1, 2, 3, 0, {BYTE_AFTER_THE_WINDOW}}};\n    return (int)w_last(table, 4);\n}}\n"
)
LAST = "static size_t w_last(size_t *count) { *count -= 1; return 0; }\n"
LAST_BY_ORDER = "count - w_last(&count)"
INLINE_INDEX = "static inline " + LAST.removeprefix("static ") + f"static inline size_t w_index(size_t count) {{ return {LAST_BY_ORDER}; }}\n"
RAISED_BOUND = (
    "static size_t w_raise(size_t *most) { *most = 4; return 0; }\n"
    "static size_t w_most(void) { size_t most = 2; return most + w_raise(&most); }\n"
)
OUTSIDE_THE_WINDOW = "4"
CLANG_WITHOUT_TREES = '#!/bin/sh\nfor a in "$@"; do [ "$a" = "{option}" ] && {{ echo "no tree" >&2; exit 1; }}; done\nexec {clang} "$@"\n'
HARNESS_WITH_PROBES = f"preprocess harness vacuity {INDUCTIVE_HARNESS}"
MAIN_FUNCTION = "int main(void)"
HARNESS_TREE = SYNTAX_TREE_LABEL.format(INDUCTIVE_HARNESS)


def _trimmed_window(tmp_path: Path, source: str, flags: tuple[str, ...] = ()) -> BackendContext:
    root = tmp_path / "proj"
    files = {
        HEADER: HEADER_TEXT, SOURCE: source, BOUNDED_HARNESS: BOUNDED_TEXT, UNBOUNDED_HARNESS: UNBOUNDED_TEXT,
        CONTRACTS: '{"loops": []}\n',
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    spec = Spec.model_validate(
        {
            "spec_id": "trimmed-window",
            "version": 1,
            "title": "last byte of a trimmed window",
            "requirement": "test",
            "target": {"function": "w_last", "signature": SIGNATURE, "returns": {"type": "unsigned"}},
            "sources": {"editable": [SOURCE], "headers": [HEADER], "include_dirs": ["include"]},
            "verification": {"harness": BOUNDED_HARNESS, "unwind": 2, "timeout_s": 300},
            "inductive": {"harness": UNBOUNDED_HARNESS, "contracts": CONTRACTS, "functions": ["w_last"]},
            "compile": {"flags": list(flags)},
            "gates": ["compile", "cbmc", "inductive"],
        }
    )
    return make_context(spec, root, tmp_path / "run", VerifyOptions(sandbox_preference="none"))


def _native_result(tmp_path: Path, source: str) -> int:
    for name, text in (("w.h", HEADER_TEXT), ("w.c", source), ("main.c", NATIVE_CALL)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    subprocess.run([str(find_clang()), "-o", "native", "w.c", "main.c"], cwd=tmp_path, check=True, timeout=120)
    return subprocess.run([str(tmp_path / "native")], check=False, timeout=60).returncode


def test_the_compiled_program_reads_past_the_window_only_in_the_order_cbmc_does_not_use(tmp_path, needs_clang):
    assert _native_result(tmp_path, IN_ONE_EXPRESSION) == BYTE_AFTER_THE_WINDOW
    assert _native_result(tmp_path, IN_ONE_LITERAL) == BYTE_AFTER_THE_WINDOW
    assert _native_result(tmp_path, IN_TWO_STATEMENTS) == 0


@pytest.mark.parametrize(
    ("source", "line", "flags", "why"),
    [
        (IN_ONE_EXPRESSION, LINE_OF_THE_EXPRESSION, (), UNFIXED_ORDER),
        (IN_ONE_LITERAL, LINE_OF_THE_LITERAL, ("-save-temps",), STORED_BY_MEMBER),
    ],
    ids=["call that changes an operand", "struct literal that reads a member it replaced"],
)
def test_both_cbmc_gates_refuse_a_result_that_depends_on_the_order(tmp_path, needs_layout_tools, source, line, flags, why):
    ctx = _trimmed_window(tmp_path, source, flags)
    place = f"{SOURCE}:{line}"
    for result in (run_cbmc(ctx), run_inductive(ctx)):
        assert result.outcome is Outcome.INCONCLUSIVE and place in result.summary and why in result.summary
        assert result.details[EVALUATION_ORDER_DETAIL] == [place] and codes(result) == [Reason.GATE_INCONCLUSIVE]
        assert [code.location.short() for code in stage_reason_codes(result)] == [place]


def test_both_cbmc_gates_pass_the_same_code_in_two_statements(tmp_path, needs_layout_tools):
    ctx = _trimmed_window(tmp_path, IN_TWO_STATEMENTS)
    for result in (run_cbmc(ctx), run_inductive(ctx)):
        assert result.outcome is Outcome.PASS, result.summary
        assert result.details[EVALUATION_ORDER_DETAIL] == []


def test_two_places_that_may_meet_are_compared_in_every_execution(tmp_path, needs_layout_tools):
    assert _native_result(tmp_path, FROM_THE_COUNTER) == 1
    apart = _trimmed_window(tmp_path / "apart", FROM_THE_TABLE)
    for result in (run_cbmc(apart), run_inductive(apart)):
        assert result.outcome is Outcome.PASS, result.summary
        assert result.details[EVALUATION_ORDER_DETAIL] == []
    meeting, place = _trimmed_window(tmp_path / "meeting", FROM_THE_COUNTER), f"{SOURCE}:{LINE_OF_THE_STORE}"
    bounded, unbounded = run_cbmc(meeting), run_inductive(meeting)
    assert bounded.outcome is Outcome.INCONCLUSIVE and f"{place} (changes log->used and uses *data" in bounded.summary
    assert UNFIXED_ORDER in bounded.summary and bounded.details[EVALUATION_ORDER_DETAIL] == [place] and not bounded.failures
    assert [code.location.short() for code in stage_reason_codes(bounded)] == [place]
    assert unbounded.outcome is Outcome.INCONCLUSIVE and OPEN_ORDER in unbounded.summary and codes(unbounded) == [Reason.PROPERTY_UNPROVED]


def test_the_inductive_gate_needs_its_checks_in_the_text_of_the_cbmc_gate(tmp_path, needs_layout_tools):
    ctx = _trimmed_window(tmp_path, FROM_THE_TABLE)
    assert run_cbmc(ctx).outcome is Outcome.PASS
    [told] = ctx.build_dir.rglob(WHOLE_PROGRAM_FILE)
    told.write_text("{}", encoding="utf-8")
    result, place = run_inductive(ctx), f"{SOURCE}:{LINE_OF_THE_STORE}"
    assert result.outcome is Outcome.INCONCLUSIVE and result.details[EVALUATION_ORDER_DETAIL] == [place], result.summary


@pytest.mark.parametrize(
    ("window", "file"),
    [
        ({"header": INLINE_INDEX, "index": "w_index(count)"}, HEADER),
        ({"harness": RAISED_BOUND, "bound": "w_most()"}, HARNESS),
    ],
    ids=["protected header", "harness"],
)
def test_approved_code_is_checked_as_well(tmp_path, needs_layout_tools, window, file):
    result = run_cbmc(window_context(tmp_path, **window))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    (found,) = result.details[EVALUATION_ORDER_DETAIL]
    (reported,) = [item for item in result.diagnostics if item.rule_id == EVALUATION_ORDER_RULE_ID]
    assert found == reported.location.short() and reported.location.file == file


def test_a_counterexample_wins_over_an_open_order(tmp_path, needs_layout_tools):
    source = LAST + "size_t w_other(size_t count);\n" + f"size_t w_other(size_t count) {{ return {LAST_BY_ORDER}; }}\n"
    result = run_cbmc(window_context(tmp_path, source=source, index=OUTSIDE_THE_WINDOW))
    assert result.outcome is Outcome.FAIL and f"In addition, src/w.c:4 (changes count and uses it in another part): {UNFIXED_ORDER}" in result.summary


def test_a_missing_syntax_tree_keeps_the_gate_from_passing(tmp_path, needs_layout_tools):
    ctx = window_context(tmp_path)
    clang = tmp_path / "clang"
    clang.write_text(CLANG_WITHOUT_TREES.format(option=AST_DUMP_FLAGS[-1], clang=find_clang()))
    clang.chmod(0o755)
    ctx.tools = replace(ctx.tools, clang=str(clang))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and f"clang tree of {HARNESS} (as written) failed with exit code 1: no tree" in result.summary
    assert result.details[EVALUATION_ORDER_DETAIL] is None


@pytest.fixture
def inductive_ctx(tmp_path):
    context = tally_context(tmp_path)
    context.tools = measured_toolchain()
    return context


def test_an_open_order_in_the_inductive_harness_alone_is_reported(inductive_ctx):
    entries = load_gate_recording()
    recorded = next(entry["stdout"] for entry in entries if entry["label"] == HARNESS_WITH_PROBES)
    text = without_banner(from_placeholders(inductive_ctx, recorded))
    first = {"offset": text.index(MAIN_FUNCTION), "col": 1, "tokLen": 1}
    place = {"begin": first, "end": first}
    line = (inductive_ctx.snapshot_dir / INDUCTIVE_HARNESS).read_text().split(MAIN_FUNCTION)[0].count("\n") + 1
    variable = {"kind": "DeclRefExpr", "referencedDecl": {"id": "0x1", "kind": "VarDecl", "name": "n"}, "range": place}
    read = {"kind": "ImplicitCastExpr", "castKind": "LValueToRValue", "inner": [variable]}
    step = {"kind": "UnaryOperator", "opcode": "++", "inner": [variable]}
    total = {"kind": "BinaryOperator", "opcode": "+", "inner": [read, step], "range": place}
    body = {"kind": "CompoundStmt", "range": place, "inner": [total]}
    function = {"kind": "FunctionDecl", "name": "main", "type": {"qualType": "int (void)"}, "loc": first, "range": place, "inner": [body]}
    tree = {"kind": "TranslationUnitDecl", "inner": [function]}
    entries = mutated(entries, HARNESS_TREE, lambda entry: entry.update(stdout=json.dumps(tree)))
    result, _ = replay_gate(inductive_ctx, entries)
    assert result.outcome is Outcome.INCONCLUSIVE and result.details[EVALUATION_ORDER_DETAIL] == [f"{INDUCTIVE_HARNESS}:{line}"]


@pytest.mark.parametrize(
    ("change", "outcome"),
    [({"exit_code": 1, "stderr": "boom"}, Outcome.ERROR), ({"stdout": "{"}, Outcome.ERROR), ({"timed_out": True}, Outcome.TIMEOUT)],
)
def test_the_inductive_gate_needs_the_tree_of_its_harness(inductive_ctx, change, outcome):
    result, _ = replay_gate(inductive_ctx, mutated(load_gate_recording(), HARNESS_TREE, lambda entry: entry.update(change)))
    assert result.outcome is outcome and INDUCTIVE_HARNESS in result.summary and NO_OPERAND_AGREEMENT in result.summary
