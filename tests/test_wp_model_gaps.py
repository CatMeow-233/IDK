from __future__ import annotations

import json
from dataclasses import replace

import pytest
from wp_support import PASS_CONSOLE, PASSING, fake_framac, fake_goal, make_project

from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import PROPERTY_REPORT_FLAG
from leanc.backends.wp.assumptions import NOT_CHECKED_BY_RTE, NOT_PROVED_CLAUSES
from leanc.backends.wp.frama_c_warnings import (
    HARMLESS_WARNING_KEYS,
    HARMLESS_WP_MESSAGES,
    UNREADABLE_CAST,
    WHAT_TO_DO,
    warning_gap,
)
from leanc.backends.wp.model_gaps import OVERRIDDEN_INITIALIZER, ModelGap
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.repair_progress import proof_repairable
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.evaluation_order import UNFIXED_ORDER
from leanc.rules.misread_annotations import DOUBLY_ROUNDED_LITERAL, GUARDED_LOOP_ASSIGNS
from leanc.rules.unmodelled_c import BIT_FIELD, MEMBER_POINTER, VOLATILE_DROPPED

UNION_WARNING = (
    "[wp:union] {place}: Warning: \n  Accessing union fields with Typed model might be unsound.\n"
    "  Please refer to WP manual.\n"
)
WARNINGS_THAT_BLOCK_A_PROOF = {
    "wp:union": UNION_WARNING.format(place="src/impl.c:2"),
    "unreadable cast": "[wp] src/impl.c:2: Warning: \n  Cast with incompatible pointers types (source: s*) (target: sint8*)\n",
    "wp:hypothesis": "[wp:hypothesis] src/impl.c:2: Warning: 'bigger' relation must be well-founded\n",
    "unknown attribute": "[kernel:attrs:unknown] src/impl.c:2: Warning: Ignoring unknown attribute: ext_vector_type\n",
    "format string": "[kernel:typing:variadic:format:nonliteral] src/impl.c:2: Warning: Call to function printf\n",
    "memory hypotheses": "[wp] src/impl.c:2: Warning: \n  Memory model hypotheses for function 'add':\n  requires x;\n",
    "a new key": "[region:new] src/impl.c:2: Warning: something\n",
    "a new message": "[wp] src/impl.c:2: Warning: skipped\n",
    "a kernel message without a key": "[kernel] src/impl.c:2: Warning: Too many initializers for array t\n",
}
CAST_ARGUMENT = "[kernel:typing:variadic] src/impl.c:2: Warning: Incorrect type for argument 2. The argument will be cast from {} to {}."
UNUSABLE_SYNTAX_TREES = {
    "another form": ({"stdout": json.dumps({"kind": "FunctionDecl"})}, Outcome.ERROR),
    "failed": ({"exit_code": 1}, Outcome.ERROR),
    "truncated": ({"output_truncated": True}, Outcome.ERROR),
    "timed out": ({"timed_out": True, "exit_code": None}, Outcome.TIMEOUT),
}
CONTRADICTION_H = """\
struct s { char c; };
/*@ requires \\valid(p) && ((char *)p)[0] == 1 && ((char *)p)[0] == 2; assigns \\nothing; ensures \\result == 0; */
int same(struct s *p);
"""
CONTRADICTION_C = '#include "add.h"\nint same(struct s *p) { return 0; }\n'
FILLED_H = """\
/*@ assigns ((char *)to)[0 .. n - 1]; */
void fill(void *to, unsigned long n);
/*@ requires 0 <= a <= 10; ensures \\result == a; */
int same(int a);
"""
FILLED_C = '#include "add.h"\nint same(int a) { int x = a; fill(&x, sizeof x); return x; }\n'
MISREAD_LITERAL = "0x1.00000100000001p0f"
MISREAD_TEXT = f"""\
# 1 "src/impl.c"
int add(int a, int b) {{
 float scale = {MISREAD_LITERAL};
 /*@ loop invariant scale != {MISREAD_LITERAL};
     for one: loop assigns a; */
 while (a < b) a++;
 return a + b; }}
"""
SAME_CONTRACT = "/*@ requires 0 <= a <= 10; assigns \\nothing; ensures \\result == a; */\nint same(int a);\n"
MISREAD_C = """\
#include "add.h"
typedef volatile int reg;
extern reg device;
struct record { char tag[2]; short value; };
union word { int i; unsigned char byte[4]; };
struct flags { unsigned mode : 3; };
/*@ requires \\valid(p) && 0 <= *p <= 10; assigns *p; ensures *p == \\old(*p) + 1 && \\result == *p; */
static int next(int *p) { *p = *p + 1; return *p; }
/*@ requires 0 <= a <= 10; assigns \\nothing; ensures \\result == a; */
static int punned(int a) { union word u; u.i = a; u.byte[0] = 77; return u.i; }
static int cut(int a) { struct flags x; x.mode = a + 8; return x.mode; }
static int ordered(int a) { int x = a; return x + next(&x); }
static int reread(void) { int *p = (int *)&device; return *p == *p; }
static int overrun(int a) { struct record r; r.value = (short)a; char *t = r.tag; t[2] = 77; return r.value; }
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
#include <stdio.h>
#include <string.h>
enum state { IDLE, BUSY };
struct pair { int first; int second; };
struct record { char tag[2]; short value; int step; };
int total;
/*@ requires \\valid(q) && 0 <= *q <= 11; assigns *q; ensures *q == \\old(*q) + 1 && \\result == *q; */
static int next(int *q) { *q = *q + 1; return *q; }
__attribute__((cold)) void show(int a, enum state state) { printf("%x %d\\n", a, state); }
int same(int a, int *p)
{
    struct pair both = {a, 0};
    struct pair copy = both;
    char text[4];
    int slot = 0;
    int t[2] = {0, 0};
    static const int offset[2] = {0, 1};
    struct record record = {{0, 0}, 0, 0};
    record.tag[slot] = 1;
    *p = next(&record.step);
    *p -= offset[1];
    memset(text, 0, sizeof text);
    total = copy.first;
    *p = next(&total);
    *p = next(&total) - 2;
    t[slot++] = a;
    return t[0] + text[1] + *p - a + record.step - 1;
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
    (failure,), (named,) = res.failures, res.diagnostics
    assert (failure.kind, failure.property_id, failure.location.short()) == ("unproved", f"model-gap:{named.rule_id}", "src/impl.c:2")
    assert named.rule_id == warning_gap(" ".join(warning.split())).rule_id != "unproved"
    assert not any(PROPERTY_REPORT_FLAG in run.argv for run in res.invocations)


def test_a_syntax_tree_with_an_unreadable_constant_is_an_error(fake_framac, monkeypatch):
    def refuse(gate, declarations):
        raise RefusedCode("clang gave no value for LAST")

    ctx = fake_framac(PASSING, PASS_CONSOLE)
    monkeypatch.setattr(wp_gate, "gaps_in_code", refuse)
    res = run_wp(ctx)
    assert res.outcome is Outcome.ERROR and "clang gave no value for LAST" in res.summary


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
    assert [failure.property_id for failure in res.failures] == ["typed_add_ensures", "model-gap:union-members"]


@pytest.mark.parametrize("key", sorted(HARMLESS_WARNING_KEYS))
def test_a_harmless_key_is_no_gap_and_a_longer_key_is(key):
    assert warning_gap(f"[{key}] src/impl.c:2: Warning: text") is None
    assert warning_gap(f"[{key}:more] src/impl.c:2: Warning: text") is not None


@pytest.mark.parametrize("message", HARMLESS_WP_MESSAGES)
def test_a_harmless_message_is_no_gap_only_when_wp_prints_it_first(message):
    assert warning_gap(f"[wp] src/impl.c:2: Warning: {message}") is None
    assert warning_gap(f"[wp] Warning: {message}") is None
    assert warning_gap(f"[wp] src/impl.c:2: Warning: other {message}") is not None
    assert warning_gap(f"[kernel] src/impl.c:2: Warning: {message}") is not None


@pytest.mark.parametrize(("warning", "harmless"), [
    ("[kernel:attrs] Warning: unexpected statement attribute cold", True),
    ("[kernel:attrs] Warning: unexpected statement attribute noreturn", False),
    (CAST_ARGUMENT.format("enum st (unsigned int)", "int"), True), (CAST_ARGUMENT.format("int", "unsigned int"), True),
    (CAST_ARGUMENT.format("long", "int"), False), (CAST_ARGUMENT.format("int *", "unsigned int *"), False),
    ("[kernel:typing:variadic] src/impl.c:2: Warning: Possible portability issues with enum type for argument 2 "
     "(use -no-variadic-strict to avoid this warning).", True),
    ("[kernel:typing:variadic] src/impl.c:2: Warning: Too many arguments: expected 1, given 2.", False),
])
def test_an_argument_that_keeps_its_size_and_a_speed_hint_are_harmless(warning, harmless):
    assert (warning_gap(warning) is None) is harmless


@pytest.mark.parametrize(("text", "rule"), [
    ("Memory model hypotheses for function 'add': requires x", "assumed-separation"),
    ("No definition for 'level' interpreted as reads nothing", "undefined-logic"),
    (UNREADABLE_CAST, "unreadable-cast"),
])
def test_a_warning_with_a_known_remedy_names_it(text, rule):
    advice = next(advice for sign, advice in WHAT_TO_DO.items() if sign in text)
    gap = warning_gap(f"[wp] src/impl.c:2: Warning: {text}")
    assert gap.problem == f"[wp] {text}: {advice}" and gap.rule_id == rule


HYPOTHESES = "[wp] src/impl.c:2: Warning: Memory model hypotheses for function 'at': /*@ behavior wp_typed_nocast: {} */ int *at(int *p, int i);"


@pytest.mark.parametrize(("clauses", "harmless"), [
    (r"ensures \separated(\result, &i_in_memory_30);", True),
    (r"ensures \separated(p, &i_in_memory_30, &k_in_memory_7); ensures \separated(\result, &i_in_memory_30);", True),
    (r"ensures \separated(\result, {&i_in_memory_30, &k_in_memory_31}, &n_in_memory_7);", True),
    (r"ensures \separated( &i_in_memory_30, &s->at, {&k_in_memory_31, &n_in_memory_32} );", True),
    (r"ensures \separated(&i_in_memory_30, {out + k | ℤ k; 0 ≤ k ≤ 1});", True),
    (r"ensures \separated({&i_in_memory_30 + 0, p}, &calls);", False),
    (r"ensures \separated(\result, {&i_in_memory_30, &calls});", False),
    (r"ensures \separated(\result, &calls, &i_in_memory_30);", False),
    (r"ensures \separated(\result, &i_in_memory_30, &calls);", False),
    (r"ensures \separated(\result, &i_in_memory_30); ensures \separated(\result, &calls);", False),
    (r"requires \separated(p, &i_in_memory_30); ensures \separated(\result, &i_in_memory_30);", False),
])
def test_only_the_separation_from_addressed_parameters_is_harmless(clauses, harmless):
    assert (warning_gap(HYPOTHESES.format(clauses)) is None) is harmless


def test_a_warning_of_lean_c_s_own_module_holds_its_advice():
    assert warning_gap("[wp] src/impl.c:2: Warning: leanc: read the cells one by one") == ModelGap("src/impl.c", 2, "read the cells one by one", "wp-correction")
    assert warning_gap("[kernel] src/impl.c:2: Warning: leanc: read the cells one by one").problem.startswith("[kernel] leanc: ")


def test_a_line_with_a_warning_in_another_form_is_a_gap():
    gap = warning_gap("[wp] Goal typed_add_ensures: Warning: Target turned to False")
    assert gap is not None and gap.file is None and "Target turned to False" in gap.problem and gap.rule_id == "frama-c-warning"


def test_a_used_bit_field_of_a_system_header_is_a_gap_that_repair_cannot_close(tmp_path, fake_framac):
    header = tmp_path / "ip.h"
    header.write_text("struct ip {\n  unsigned version : 4;\n};\n")
    place = {"begin": {"offset": 14, "col": 3, "tokLen": 8, "file": str(header)}, "end": {}}
    field = {"id": "0x1", "kind": "FieldDecl", "name": "version", "isBitfield": True, "isReferenced": True, "type": {"qualType": "unsigned int"}, "range": place}
    record = {"kind": "RecordDecl", "name": "ip", "range": place, "inner": [field]}
    tree = {"kind": "TranslationUnitDecl", "inner": [record, {"kind": "VarDecl", "name": "environ", "range": place}]}
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, syntax_tree={"stdout": json.dumps(tree)}))
    assert res.outcome is Outcome.INCONCLUSIVE and f"{header}:2: bit-field 'version'" in res.summary
    assert not proof_repairable(_verified(res))


def test_text_that_frama_c_misreads_blocks_the_proof_at_its_line(fake_framac):
    kept = MISREAD_TEXT.replace("{", "{{").replace("}", "}}")
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, clang_text=MISREAD_TEXT, unit_text=kept, pass_text=kept))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    literal = DOUBLY_ROUNDED_LITERAL.format(MISREAD_LITERAL)
    assert sorted((gap["line"], gap["problem"]) for gap in res.details["model_gaps"]) == [(2, literal), (3, literal), (4, GUARDED_LOOP_ASSIGNS)]
    assert [found.rule_id for found in res.diagnostics] == ["doubly-rounded-literal", "doubly-rounded-literal", "guarded-loop-assigns"]


@pytest.mark.parametrize(("answer", "outcome"), UNUSABLE_SYNTAX_TREES.values(), ids=UNUSABLE_SYNTAX_TREES)
def test_a_syntax_tree_that_cannot_be_read_ends_without_a_verdict(fake_framac, answer, outcome):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, syntax_tree=answer))
    assert res.outcome is outcome and "syntax tree" in res.summary


def test_a_lost_side_effect_without_a_place_blocks_the_proof(fake_framac):
    note = {"stderr": "note: previous initialization is here (side effects may not occur at run time)\n"}
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, initializers=note))
    assert res.outcome is Outcome.INCONCLUSIVE and OVERRIDDEN_INITIALIZER in res.summary
    assert res.failures[0].location is None and not proof_repairable(_verified(res))


@pytest.mark.parametrize("answer", [{"exit_code": 1}, {"output_truncated": True}, {"timed_out": True, "exit_code": None}])
def test_preprocessed_text_that_clang_cannot_read_ends_without_a_verdict(fake_framac, answer):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, initializers=answer))
    assert res.outcome is Outcome.ERROR and "its own preprocessed text of src/impl.c" in res.summary


def test_no_clang_is_an_error(fake_framac):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    ctx.tools = replace(ctx.tools, clang=None)
    res = run_wp(ctx)
    assert res.outcome is Outcome.ERROR and "clang not found" in res.summary


def test_a_proof_names_what_wp_does_not_check(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE))
    text = "\n".join(res.details["assumptions"])
    assert "comparison of pointers into different objects" in NOT_CHECKED_BY_RTE and NOT_CHECKED_BY_RTE in text
    assert "\\from" in NOT_PROVED_CLAUSES and NOT_PROVED_CLAUSES in text
    assert "a char pointer included, are taken never to reach the same memory" in text


def test_a_contradiction_that_wp_cannot_read_is_not_proved(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=CONTRADICTION_H, src=CONTRADICTION_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE and "4/4 goals proved" in res.summary, res.summary
    ((file, line, problem),) = [(gap["file"], gap["line"], gap["problem"]) for gap in res.details["model_gaps"]]
    assert (file, line) == ("include/add.h", 2) and WHAT_TO_DO[UNREADABLE_CAST] in problem


def test_a_write_through_a_pointer_that_wp_lost_is_not_proved_away(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=FILLED_H, src=FILLED_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE and "5/5 goals proved" in res.summary, res.summary
    ((file, line, problem),) = [(gap["file"], gap["line"], gap["problem"]) for gap in res.details["model_gaps"]]
    assert (file, line) == ("src/impl.c", 2) and WHAT_TO_DO[UNREADABLE_CAST] in problem


def test_code_that_wp_misreads_is_not_proved_although_every_goal_is(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=SAME_CONTRACT, src=MISREAD_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    gaps = {(gap["file"], gap["line"], gap["problem"]) for gap in res.details["model_gaps"]}
    lines = {text: number for number, text in enumerate(MISREAD_C.splitlines(), 1)}
    line_of = {name: next(line for text, line in lines.items() if name in text) for name in ("punned", "mode :", "ordered", "reread", "overrun")}
    assert {("src/impl.c", line_of["mode :"], f"bit-field 'mode': {BIT_FIELD}"), ("src/impl.c", line_of["ordered"], UNFIXED_ORDER),
            ("src/impl.c", line_of["reread"], VOLATILE_DROPPED), ("src/impl.c", line_of["overrun"], MEMBER_POINTER)} < gaps
    (union,) = [gap for gap in gaps if gap[2].startswith("[wp:union]")]
    assert union[:2] == ("src/impl.c", line_of["punned"]) and len(gaps) == 5


def test_the_same_kinds_of_code_written_out_are_proved(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=HONEST_H, src=HONEST_C, function="same", wp={"provers": ["alt-ergo", "z3"]}))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["model_gaps"] == [] and res.details["memory_model"] == "Typed+nocast"
