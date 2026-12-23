from __future__ import annotations

import pytest
from wp_support import PASS_CONSOLE, PASSING, fake_framac, fake_goal, make_project, variables_in_memory

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import FRAMA_C_LIBC_VARIABLES, PROPERTY_REPORT_FLAG
from leanc.backends.wp.frama_c_warnings import HARMLESS_WARNING_KEYS, HARMLESS_WP_MESSAGES, warning_gap
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.repair_loop import proof_repairable
from leanc.rules.unmodelled_c import BIT_FIELD, UNFIXED_ORDER, VOLATILE_DROPPED

UNION_WARNING = (
    "[wp:union] {place}: Warning: \n  Accessing union fields with Typed model might be unsound.\n"
    "  Please refer to WP manual.\n"
)
WARNINGS_THAT_BLOCK_A_PROOF = {
    "wp:union": UNION_WARNING.format(place="src/impl.c:2"),
    "wp:hypothesis": "[wp:hypothesis] src/impl.c:2: Warning: 'bigger' relation must be well-founded\n",
    "unknown attribute": "[kernel:attrs:unknown] src/impl.c:2: Warning: Ignoring unknown attribute: ext_vector_type\n",
    "format string": "[kernel:typing:variadic:format:nonliteral] src/impl.c:2: Warning: Call to function printf\n",
    "memory hypotheses": "[wp] src/impl.c:2: Warning: \n  Memory model hypotheses for function 'add':\n  requires x;\n",
    "a new key": "[region:new] src/impl.c:2: Warning: something\n",
    "a new message": "[wp] src/impl.c:2: Warning: skipped\n",
    "a kernel message without a key": "[kernel] src/impl.c:2: Warning: Too many initializers for array t\n",
}
NOT_A_SYNTAX_TREE = {"kind": "FunctionDecl"}
SAME_CONTRACT = "/*@ requires 0 <= a <= 10; assigns \\nothing; ensures \\result == a; */\nint same(int a);\n"
MISREAD_C = """\
#include "add.h"
extern volatile int device;
union word { int i; unsigned char byte[4]; };
struct flags { unsigned mode : 3; };
/*@ requires \\valid(p) && 0 <= *p <= 10; assigns *p; ensures *p == \\old(*p) + 1 && \\result == *p; */
static int next(int *p) { *p = *p + 1; return *p; }
/*@ requires 0 <= a <= 10; assigns \\nothing; ensures \\result == a; */
static int punned(int a) { union word u; u.i = a; u.byte[0] = 77; return u.i; }
static int cut(int a) { struct flags x; x.mode = a + 8; return x.mode; }
static int ordered(int a) { int x = a; return x + next(&x); }
static int reread(void) { int *p = (int *)&device; return *p == *p; }
int same(int a) { return a; }
"""
HONEST_H = """\
extern int total;
/*@ requires 0 <= a <= 10 && \\valid(p) && \\separated(p, &total);
    assigns total, *p;
    ensures \\result == a && total == a + 2 && *p == a; */
int same(int a, int *p);
"""
HONEST_C = """\
#include "add.h"
#include <string.h>
struct pair { int first; int second; };
int total;
/*@ requires \\valid(q) && 0 <= *q <= 11; assigns *q; ensures *q == \\old(*q) + 1 && \\result == *q; */
static int next(int *q) { *q = *q + 1; return *q; }
int same(int a, int *p)
{
    struct pair both = {a, 0};
    struct pair copy = both;
    char text[4];
    int slot = 0;
    int t[2] = {0, 0};
    memset(text, 0, sizeof text);
    total = copy.first;
    *p = next(&total);
    *p = next(&total) - 2;
    t[slot++] = a;
    return t[0] + text[1];
}
"""


def _verified(res) -> VerificationResult:
    return VerificationResult(spec_id="s", spec_hash="h", run_id="r", status=Status.UNKNOWN,
                              stages=[res.model_copy(update={"required": True})])


@pytest.mark.parametrize("warning", WARNINGS_THAT_BLOCK_A_PROOF.values(), ids=WARNINGS_THAT_BLOCK_A_PROOF)
def test_a_warning_not_known_to_be_harmless_blocks_the_proof_at_its_line(fake_framac, warning):
    res = run_wp(fake_framac(PASSING, warning * 2 + PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE and "WP's model does not cover this code" in res.summary
    assert "6/6 goals proved" in res.summary and "src/impl.c:2: [" in res.summary
    (failure,) = res.failures
    assert (failure.kind, failure.property_id, failure.location.short()) == ("unproved", "model-gap", "src/impl.c:2")
    assert not any(PROPERTY_REPORT_FLAG in run.argv for run in res.invocations)


@pytest.mark.parametrize(("place", "repairable"), [("src/impl.c:2", True), ("include/add.h:4", False)])
def test_only_a_gap_in_editable_code_is_open_to_repair(fake_framac, place, repairable):
    res = run_wp(fake_framac(PASSING, UNION_WARNING.format(place=place) + PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE and place in res.summary
    assert proof_repairable(_verified(res)) is repairable


def test_a_gap_without_a_place_is_named_and_not_open_to_repair(fake_framac):
    warning = "[wp] Warning: No definition for 'level' interpreted as reads nothing\n"
    res = run_wp(fake_framac(PASSING, warning + PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE and "a reads clause or a definition in the protected header" in res.summary
    assert res.failures[0].location is None and not proof_repairable(_verified(res))


def test_a_gap_is_named_beside_an_unproved_goal(fake_framac):
    goals = [fake_goal("ensures", passed=False, verdict="timeout"), *PASSING[1:]]
    res = run_wp(fake_framac(goals, UNION_WARNING.format(place="src/impl.c:2") + PASS_CONSOLE.replace("6 / 6", "5 / 6")))
    assert res.outcome is Outcome.INCONCLUSIVE
    assert [failure.property_id for failure in res.failures] == ["typed_add_ensures", "model-gap"]


@pytest.mark.parametrize("key", sorted(HARMLESS_WARNING_KEYS))
def test_a_harmless_key_is_no_gap_and_a_longer_key_is(key):
    assert warning_gap(f"[{key}] src/impl.c:2: Warning: text") is None
    assert warning_gap(f"[{key}:more] src/impl.c:2: Warning: text") is not None


@pytest.mark.parametrize("message", HARMLESS_WP_MESSAGES)
def test_a_harmless_message_is_no_gap_only_when_wp_prints_it_first(message):
    assert warning_gap(f"[wp] src/impl.c:2: Warning: {message}") is None and warning_gap(f"[wp] Warning: {message}") is None
    assert warning_gap(f"[wp] src/impl.c:2: Warning: other {message}") is not None
    assert warning_gap(f"[kernel] src/impl.c:2: Warning: {message}") is not None


def test_a_line_with_a_warning_in_another_form_is_a_gap():
    gap = warning_gap("[wp] Goal typed_add_ensures: Warning: Target turned to False")
    assert gap is not None and gap.file is None and "Target turned to False" in gap.problem


def test_a_used_bit_field_of_a_system_header_is_a_gap_that_repair_cannot_close(tmp_path, fake_framac):
    header = tmp_path / "ip.h"
    header.write_text("struct ip {\n  unsigned version : 4;\n};\n")
    place = {"begin": {"offset": 14, "col": 3, "tokLen": 8, "file": str(header)}, "end": {}}
    field = {"kind": "FieldDecl", "name": "version", "isBitfield": True, "isReferenced": True, "range": place}
    record = {"kind": "RecordDecl", "name": "ip", "range": place, "inner": [field]}
    tree = {"kind": "TranslationUnitDecl", "inner": [record, {"kind": "VarDecl", "name": "environ", "range": place}]}
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, syntax_tree=tree))
    assert res.outcome is Outcome.INCONCLUSIVE and f"{header}:2: bit-field 'version'" in res.summary
    assert not proof_repairable(_verified(res)) and variables_in_memory(res) == list(FRAMA_C_LIBC_VARIABLES)


def test_a_syntax_tree_that_cannot_be_read_is_an_error(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, syntax_tree=NOT_A_SYNTAX_TREE))
    assert res.outcome is Outcome.ERROR and "syntax tree" in res.summary


def test_code_that_wp_misreads_is_not_proved_although_every_goal_is(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=SAME_CONTRACT, src=MISREAD_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    gaps = {(gap["file"], gap["line"], gap["problem"]) for gap in res.details["model_gaps"]}
    lines = {text: number for number, text in enumerate(MISREAD_C.splitlines(), 1)}
    line_of = {name: next(line for text, line in lines.items() if name in text) for name in ("punned", "mode :", "ordered", "reread")}
    assert {("src/impl.c", line_of["mode :"], f"bit-field 'mode': {BIT_FIELD}"), ("src/impl.c", line_of["ordered"], UNFIXED_ORDER),
            ("src/impl.c", line_of["reread"], VOLATILE_DROPPED)} < gaps
    (union,) = [gap for gap in gaps if gap[2].startswith("[wp:union]")]
    assert union[:2] == ("src/impl.c", line_of["punned"]) and len(gaps) == 4


def test_the_same_kinds_of_code_written_out_are_proved(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=HONEST_H, src=HONEST_C, function="same", wp={"provers": ["alt-ergo", "z3"]}))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["model_gaps"] == [] and res.details["memory_model"] == "Typed+nocast"
