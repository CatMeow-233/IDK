from __future__ import annotations

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
    GOOD_CONTRACT,
    PASS_CONSOLE,
    PASSING,
    SMOKE_GOAL,
    fake_framac,
    fake_goal,
    fake_run,
    make_project,
)

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import PROPERTY_REPORT_FLAG
from leanc.backends.wp.assumed_properties import (
    AssumedProperty,
    imported_modules,
    inline_assembly,
    parse_property_report,
)
from leanc.backends.wp.assumptions import ASSUMED_WITHOUT_PROOF, FRAMA_C_WARNING, UNDEFINED_LOGIC_READS_NOTHING
from leanc.backends.wp.console import SKIPPED_RTE_GUARDS
from leanc.foundation.status import Outcome

RULE = "-" * 80 + "\n"
REPORT = (
    f"[report] Computing properties status...\n{RULE}--- Global Properties\n{RULE}\n"
    "[  Valid  ] Axiomatic 'Facts'\n            axiomatic Facts\n            by Frama-C kernel.\n"
    "[ Extern  ] Axiom 'weight_range'\n            axiom weight_range\n            Unverifiable but considered Valid.\n"
    f"\n{RULE}--- Properties of Function 'read_sensor'\n{RULE}\n"
    "[ Extern  ] Post-condition for 'big' (\"include/a.h\", line 20)\n            ensures\n            in_range:\n"
    "              0 <= \\result &&\n              \\result <= 100\n            Unverifiable but considered Valid.\n"
    "[ Extern  ] Frees/Allocates nothing/nothing \n            allocates \\nothing;\n"
    "            Unverifiable but considered Valid.\n"
    f"\n{RULE}--- Status Report Summary\n{RULE}     1 Completely validated\n     3 Considered valid\n     4 Total\n{RULE}"
)
READ_SENSOR_CLAUSE = AssumedProperty(
    "read_sensor", "Post-condition for 'big' (\"include/a.h\", line 20)", "ensures in_range: 0 <= \\result && \\result <= 100"
)
UNREADABLE_REPORTS = {
    "cut before its summary": {"stdout": REPORT.partition("--- Status Report Summary")[0]},
    "an entry in another form": {"stdout": REPORT.replace("[ Extern  ] Axiom", "[ External ] Axiom")},
    "empty": {"stdout": ""},
    "truncated": {"stdout": REPORT, "output_truncated": True},
    "failed": {"stdout": REPORT, "exit_code": 1},
    "timed out": {"stdout": REPORT, "timed_out": True, "exit_code": None},
}
ANNOTATIONS_WITH_IMPORTS = r"""
/* import why3: not::An_annotation; */
/*@ import why3: real::Trigonometry; */
/*@ import \wp::why3: // Frama-C keeps this comment; it ends the line
      number::Gcd \as G; import why3: real::Trigonometry;*/
/*@ module Outer { axiom low: \true; import why3 : int::Abs; } */
/*@ import Outer; import Outer::Inner \as I; */
/*@ ensures \result.import == (0 ? 1 : 2); */
struct s { int import; } read(void);
"""
TEXT_WITH_ASSEMBLY = r"""# 1 "src/impl.c"
#define fence() __asm__("")
/* asm */ /*@ assert asm: \true; */ const char *asm_name = "asm";
# 7 "include/a.h" 1
int f(void) __asm__
  ("g"); inline void h(void) { asm("" ::: "memory"); __asm volatile("nop"); }
"""
CAST_WARNING = "[wp] src/impl.c:{line}: Warning: \n  Cast with incompatible pointers types (source: sint32*) (target: uint8*)\n"
UNION_WARNING = (
    "[wp:union] src/impl.c:{line}: Warning: \n  Accessing union fields with Hoare model might be unsound.\n"
    "  Please refer to WP manual.\n"
)
UNDEFINED_PREDICATE_WARNING = "[wp] Warning: No definition for 'sorted' interpreted as reads nothing\n"
MEMORY_MODEL_HYPOTHESIS = (
    "[wp] src/impl.c:3: Warning: \n  Memory model hypotheses for function '{function}':\n"
    + "  requires \\separated(device_register, &device_state);\n" * 9 + "  requires \\valid(last);\n"
)
PUNNING_H = """\
extern int counter;
union word { int i; unsigned char byte[4]; };
/*@ assigns \\nothing; ensures \\result == 0; */
static inline int fence(int a)
{
    int r = 0;
    __asm__ ("incl counter(%%rip)" : "=r"(r) : "r"(a) : "memory");
    return 0;
}
/*@ requires 0 <= a <= 10; assigns \\nothing; ensures \\result == a; ensures counter == \\old(counter); */
int same(int a);
"""
PUNNING_C = """\
#include "add.h"
int counter;
int same(int a)
{
    union word u;
    u.i = a;
    u.byte[0] = 77;
    return u.i + fence(a);
}
"""
UNDEFINED_LOGIC_H = """\
extern int level;
/*@ axiomatic Order { predicate sorted{L}(int *a); } */
/*@ axiomatic Sum { logic integer total(int *a); } */
/*@ axiomatic Level { logic integer current{L} reads level; predicate settled{L}(int *a); } */
/*@ requires \\valid(a) && \\separated(a, &level) && sorted(a) && total(a) == 3 && settled(a);
    assigns *a;
    ensures sorted(a) && total(a) == 3 && settled(a); */
int put(int *a);
"""
UNDEFINED_LOGIC_C = '#include "add.h"\nint put(int *a) { *a = 9; return 0; }\n'
TRIGONOMETRY_H = """\
#define THEORY real::Trigonometry
/*@ import why3: THEORY; */
/*@ requires 0 <= a <= 10; assigns \\nothing; ensures Trigonometry::cos(0.0) == 1.0; ensures \\result == a; */
int same(int a);
"""
ASSUMING_H = """\
#ifndef ADD_H
#define ADD_H
#include <stdlib.h>
#include "FRAMAC_SHARE/sensor.h"
#define RANGE_AXIOM weight_range
#define JOINED(a, b) a##b
/*@ axiomatic Weight {
      logic integer weight(integer n) reads \\nothing;
      axiom RANGE_AXIOM: \\forall integer n; 0 <= weight(n) <= 100;
      axiom nonnegative: \\forall integer n; 0 <= weight(n);
      axiom JOINED(ato, i): weight(0) == 0;
    } */
/*@ requires -1000 <= a <= 1000 && 0 <= b <= 1000;
    assigns \\nothing;
    ensures \\result == a + b;
    admit ensures \\result != 7; */
int add(int a, int b);
#endif
"""
SENSOR_H = """\
/*@ assigns \\nothing;
    ensures bounded: 0 <= \\result <= 100;
    behavior cold: assumes n < 0; ensures \\result == 0; */
int read_sensor(int n);
"""
ASSUMING_C = """\
#include "add.h"

int add(int a, int b)
{
    int sensed = read_sensor(a);
    return a + abs(b) + sensed - sensed;
}
"""


def _assumed_statements(res) -> list[str]:
    return [text for text in res.details["assumptions"] if ASSUMED_WITHOUT_PROOF in text or "could not be listed" in text]


def _warning_statements(res) -> list[str]:
    return [text for text in res.details["assumptions"] if FRAMA_C_WARNING in text]


def test_the_property_report_is_read_entry_by_entry():
    assert parse_property_report(REPORT) == [
        AssumedProperty(None, "Axiom 'weight_range'", "axiom weight_range"),
        READ_SENSOR_CLAUSE,
        AssumedProperty("read_sensor", "Frees/Allocates nothing/nothing", "allocates \\nothing;"),
    ]


def test_a_report_with_nothing_assumed_is_an_empty_list():
    assert parse_property_report("[report] Computing properties status...\n--- No status to report\n") == []
    summary = f"--- Status Report Summary\n{RULE}     1 Completely validated\n     1 Total\n"
    assert parse_property_report(summary) == []


@pytest.mark.parametrize("report", UNREADABLE_REPORTS.values(), ids=UNREADABLE_REPORTS)
def test_an_unreadable_report_is_named_and_never_changes_the_verdict(fake_framac, report):
    res = run_wp(fake_framac(PASSING, UNDEFINED_PREDICATE_WARNING + PASS_CONSOLE, property_report=report))
    assert res.outcome is Outcome.PASS, res.summary
    (statement,) = _assumed_statements(res)
    assert len(_warning_statements(res)) == 1
    assert "could not be listed" in statement and "read the protected headers" in statement


def test_what_no_frama_c_header_spells_is_listed_in_full(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, property_report={"stdout": REPORT}))
    axiom, contract = _assumed_statements(res)
    assert axiom.endswith("global annotations: Axiom 'weight_range'")
    assert "read_sensor(): " in contract and f"{READ_SENSOR_CLAUSE.label}: {READ_SENSOR_CLAUSE.text}" in contract


def test_modules_loaded_from_outside_the_text_are_named_once():
    assert imported_modules([ANNOTATIONS_WITH_IMPORTS, ANNOTATIONS_WITH_IMPORTS]) == [
        "why3: real::Trigonometry", "\\wp::why3: number::Gcd \\as G", "why3 : int::Abs",
    ]


def test_a_function_with_generated_clauses_is_named_and_the_list_is_not_called_empty(fake_framac):
    console = ("[kernel:annot:missing-spec] src/impl.c:4: Warning: \n  Neither code nor explicit exits and terminates for "
               "function read_sensor, generating default clauses\n" + PASS_CONSOLE)
    res = run_wp(fake_framac(PASSING, console))
    assert res.outcome is Outcome.PASS and not _assumed_statements(res)
    assert any("clauses generated for: read_sensor" in text for text in res.details["assumptions"])
    assert not _warning_statements(res)


def test_inline_assembly_is_found_where_it_is_code():
    assert inline_assembly([TEXT_WITH_ASSEMBLY, TEXT_WITH_ASSEMBLY]) == ["include/a.h:7", "include/a.h:8"]


def test_every_warning_is_named_once_with_all_its_places(fake_framac):
    casts = "".join(CAST_WARNING.format(line=line) for line in range(40, 9, -1))
    unions = "".join(UNION_WARNING.format(line=line) for line in (9, 8, 9))
    res = run_wp(fake_framac(PASSING, casts + unions + PASS_CONSOLE))
    assert res.outcome is Outcome.PASS and not _assumed_statements(res)
    cast, union = _warning_statements(res)
    assert cast.endswith("(" + ", ".join(f"src/impl.c:{line}" for line in range(40, 9, -1)) + ")")
    assert union == (
        f"{FRAMA_C_WARNING}: [wp:union] Accessing union fields with Hoare model might be unsound. Please refer to WP "
        "manual. (src/impl.c:9, src/impl.c:8)"
    )


def test_every_memory_model_hypothesis_is_listed_in_full(fake_framac):
    functions = [f"helper_{number}" for number in range(25)]
    console = "".join(MEMORY_MODEL_HYPOTHESIS.format(function=name) for name in functions) + PASS_CONSOLE
    res = run_wp(fake_framac(PASSING, console))
    listed = [text for text in res.details["assumptions"] if text.endswith("; requires \\valid(last);")]
    assert [text.split(": ")[1] for text in listed] == functions and not _warning_statements(res)


def test_a_warning_without_a_place_is_named_and_the_list_is_not_called_empty(fake_framac):
    skipped = "".join(f"{message}\n" for message in SKIPPED_RTE_GUARDS)
    res = run_wp(fake_framac(PASSING, skipped + UNDEFINED_PREDICATE_WARNING + PASS_CONSOLE))
    assert res.outcome is Outcome.PASS and not _assumed_statements(res)
    assert _warning_statements(res) == [f"{FRAMA_C_WARNING}: [wp] No definition for 'sorted' interpreted as reads nothing"]
    assert any(UNDEFINED_LOGIC_READS_NOTHING in text for text in res.details["assumptions"])


def test_a_proof_of_a_wrong_function_names_the_union_and_the_assembly_it_rests_on(tmp_path, needs_framac):
    ctx = make_project(tmp_path, header=PUNNING_H, src=PUNNING_C, function="same")
    res = run_wp(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    (assembly,) = _assumed_statements(res)
    assert assembly.endswith("inline assembly changes only the outputs in its operand list: include/add.h:7")
    clobber, union = sorted(_warning_statements(res))
    assert "[kernel:asm:clobber] " in clobber and clobber.endswith("(include/add.h:7)")
    assert "[wp:union] " in union and all(f"src/impl.c:{line}" in union for line in (6, 7, 8))


def test_frama_c_warns_about_one_of_three_predicates_it_takes_to_ignore_the_written_memory(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=UNDEFINED_LOGIC_H, src=UNDEFINED_LOGIC_C, function="put"))
    assert res.outcome is Outcome.PASS, res.summary
    assert _warning_statements(res) == [f"{FRAMA_C_WARNING}: [wp] No definition for 'sorted' interpreted as reads nothing"]
    assert any(UNDEFINED_LOGIC_READS_NOTHING in text for text in res.details["assumptions"])


def test_only_a_pass_is_followed_by_the_property_report(fake_framac):
    unproved = [fake_goal("ensures", passed=False, verdict="timeout"), *PASSING[1:]]
    res = run_wp(fake_framac(unproved, PASS_CONSOLE.replace("6 / 6", "5 / 6")))
    assert res.outcome is Outcome.INCONCLUSIVE and res.details["assumed_properties"] is None
    assert not any(PROPERTY_REPORT_FLAG in i.argv for i in res.invocations)


def test_a_contradiction_that_only_the_repeated_smoke_tests_find_ends_without_the_property_report(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, cpu_limited_runs=[fake_run({SMOKE_GOAL: "valid"})]))
    assert res.outcome is Outcome.INCONCLUSIVE and [f.kind for f in res.failures] == ["vacuity"]
    assert not any(PROPERTY_REPORT_FLAG in i.argv for i in res.invocations)


def test_a_proof_that_assumes_nothing_says_so(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=ADD_C))
    assert res.outcome is Outcome.PASS, res.summary
    (statement,) = _assumed_statements(res)
    assert statement.endswith("inline assembly, contracts of functions without a body): none")
    assert not _warning_statements(res)


def test_a_proof_from_the_axioms_of_a_why3_module_names_the_module(tmp_path, needs_framac):
    source = '#include "add.h"\nint same(int a) { return a; }\n'
    res = run_wp(make_project(tmp_path, header=TRIGONOMETRY_H, src=source, function="same", wp={"provers": ["z3"]}))
    assert res.outcome is Outcome.PASS, res.summary
    (statement,) = _assumed_statements(res)
    assert statement.endswith("the axioms of imported modules: why3: real::Trigonometry")


def test_every_assumed_property_of_the_project_is_listed_and_the_libc_is_counted(tmp_path, needs_framac):
    ctx = make_project(tmp_path, header=ASSUMING_H, src=ASSUMING_C)
    sensor = "include/FRAMAC_SHARE/sensor.h"
    for root in (ctx.project_root, ctx.snapshot_dir):
        (root / sensor).parent.mkdir()
        (root / sensor).write_text(SENSOR_H)
    ctx.spec.sources.headers.append(sensor)
    res = run_wp(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    axioms, sensor_contract, target, library = _assumed_statements(res)
    assert axioms.endswith("global annotations: Axiom 'atoi'; Axiom 'nonnegative'; Axiom 'weight_range'")
    assert "read_sensor(): " in sensor_contract
    for clause in ("ensures bounded: 0 <= \\result <= 100", "Post-condition for 'cold'", "assigns \\nothing;"):
        assert clause in sensor_contract
    assert "add(): " in target and "\\result != 7" in target
    assert "from Frama-C's own headers: the contracts of abs; " in library
    listed = res.details["assumed_properties"]["frama_c_headers"]
    assert {item["function"] for item in listed} == {"abs", None}
