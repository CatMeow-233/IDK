from __future__ import annotations

import re
import signal
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE, converted, enum_context
from front_end_words_support import run_in
from inductive_build_support import RETURN_ONLY, SCANNED, scanned_inductively
from record_layout_support import HARNESS, PLAIN_HEADER, SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.findings import HOW_TO_STAY_WITHIN_THE_LIMIT
from leanc.backends.cbmc.library_models import model_sections
from leanc.backends.inductive.harness_operands import NOT_TOLD_TO_THE_EDITABLE_CODE
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import children, parsed_tree
from leanc.rules.inserted_checks import CHECKED_VALUE, WRITES_TO_A_LITERAL
from leanc.rules.library_models import MEASURED_MODELS, OWN_MODELS, TEXT_ENDS
from leanc.rules.writable_literals import LITERAL_TEST, MAY_WRITE_TO_A_LITERAL, READERS, WRITERS, WRITTEN_ARGUMENTS, literal_test
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
DECLARED = """typedef unsigned long size_t;
char *strchr(const char *, int); char *strrchr(const char *, int); char *strcpy(char *, const char *); int strcmp(const char *, const char *);
void *memset(void *, int, size_t); void *memcpy(void *, const void *, size_t); int printf(const char *, ...); long strtol(const char *, char **, int);
unsigned long __isoc23_strtoul(const char *, char **, int);
struct s { char *name; const char *text; }; struct pair { char a, b; }; union u { const char *text; char *name; };
struct log { void (*emit)(char *); }; struct shared { char *slot[2]; }; typedef int four __attribute__((vector_size(16)));
"""
HELPERS = """static char *names[] = {"first", "second"}; static const char *const words[] = {"in", "out"};
static char *name(void) { return "name"; }
static char *skip(const char *p) { return (char *)p + 1; }
static void put(char *p, int k) { p[k & 1] = 'x'; }
static void put_later(char *p, int k) { put(p + 1, k); }
static void look(char *p, int k) { if (p[k & 1] == 'x') printf("%d", k); }
static void look_at(char *p) { look(p, 0); }
static void keep(four v) { (void)v; }
static char *passed(int count, ...) { __builtin_va_list list; __builtin_va_start(list, count); char *p = __builtin_va_arg(list, char *); __builtin_va_end(list); return p; }
"""
WRITING = {
    "variable": 'char *p = "ab"; p[k & 1] = 0;',
    "same_value": 'char *p = "ab"; char kept = p[0]; p[0] = kept;',
    "choice": 'char own[4]; char *p = k ? "ab" : own; *p = 1; char *q = k ? own : "cd"; *q = 1;',
    "returned": "*name() = 1;",
    "parameter": 'put("ab", k);',
    "two_calls": 'put_later("abc", k);',
    "table": "names[k & 1][1]++;",
    "member": 'struct s made = {.name = "ab"}, *p = &made; --p->name[0];',
    "through_the_text": '"ab"[0] = 1; ("cd")[k & 1] += 1; *"ef" = 1;',
    "address": 'char(*p)[3] = &"ab"; (*p)[0] = 0;',
    "comma": 'char *p = (k++, "ab"); *p = 1;',
    "extension": 'char *p = __extension__ "ab"; *p = 1;',
    "arithmetic": 'char *p = 1 + "ab"; *p-- = 1; *p = 2;',
    "const_dropped": 'const char *p = "ab"; *(char *)p = 1;',
    "const_member": "*(char *)words[k & 1] = 1;",
    "const_through_a_union": 'union u both = {.text = "ab"}; *both.name = 1;',
    "const_copied": 'const char *p = "ab"; char *q; memcpy(&q, &p, sizeof q); *q = 1;',
    "const_through_a_call": 'skip("ab")[0] = 1;',
    "found": "*strchr(\"a/b\", '/') = 0;",
    "found_last": 'const char *path = "a/b"; char *end = strrchr(path, \'/\'); if (end) *end = 0;',
    "behind_a_number": 'char *end; if (strtol("12", &end, 10) == 12) *end = 1;',
    "end_of_a_number": 'const char *p = "01234567"; k = (int)strtol("12", (char **)p, 10);',
    "behind_a_c23_number": 'char *end; if (__isoc23_strtoul("0b12", &end, 0) == 1) *end = 1;',
    "end_of_a_c23_number": 'const char *p = "01234567"; k = (int)__isoc23_strtoul("12", (char **)p, 10);',
    "varying": 'char *p = passed(1, "ab"); *p = 1;',
    "another_type": 'char *p = "abcd"; *(short *)p = 1;',
    "record": 'struct pair *p = (struct pair *)"abcd"; p->b = 1;',
    "shared_slot": 'struct shared all; all.slot[0] = "ab"; char **p = all.slot; **p = 1;',
    "copied_into": 'char *p = "ab"; strcpy(p, "cd");',
    "cleared": 'memset((void *)"ab", 0, 1);',
    "copied_twice": 'char own[4]; char *p = own; memcpy(memcpy(k ? "ef" : "ab", "cd", (size_t)k), "ef", 1); memcpy(p, memset(p, 0, 2), 1);',
    "index_first": 'char *p = "ab"; 1[p] = 1;',
    "row_of_a_vector": 'four *p = (four *)"0123456789abcde"; (*p)[k & 3] = 1;',
    "stored_atomically": 'char *p = "ab"; __atomic_store_n(p, 1, 0);',
    "stored_synchronously": 'char *p = "ab"; __sync_fetch_and_add(p, 1);',
    "loaded_into": 'char c = 1, *p = "a"; __atomic_load(&c, p, 0);',
    "exchanged_into": 'char c = 1, d = 2, *p = "a"; __atomic_exchange(&c, &d, p, 0);',
    "expected_value": 'char c = 1, *p = "a"; __atomic_compare_exchange_n(&c, p, 2, 0, 0, 0);',
    "overflow_result": 'char *p = "abcd"; __builtin_add_overflow(1, k, (int *)p);',
    "stepped": 'char *p = "abcd"; *p++ = 1;',
    "stepped_first": 'char *p = "abcd"; (p += 1)[0] = 1; *++p = 2;',
    "joined": 'char *p = "a\\x41"\n  "b\\"\\\\  c"; *p = 1;',
    "function_name": "*(char *)__func__ = 1;",
    "whole_function_name": "char *p = (char *)__PRETTY_FUNCTION__; *p = 1;",
}
HONEST = {
    "variable": 'char *p = "ab"; if (p[k & 1] == 0) p = "c"; char own[] = "ab"; own[k & 1] = *p; p = own; p[1] = 0;',
    "choice": 'char own[4] = "abc"; char *p = k ? "ab" : own; if (p == own) *p = 1;',
    "returned": 'if (*name() == 1) printf("%s", "name");',
    "parameter": 'char own[4] = "abc"; look("ab", k); put(own, k); look(own, k); put_later(own, k);',
    "table": "char own[4]; char *kept = names[1]; names[1] = own; names[1][1] = 1; names[1] = kept; look(names[k & 1], k);",
    "member": 'struct s made = {"ab", "cd"}; struct s *p = &made; p->text = p->name; p->name = "ef"; look(p->name, k);',
    "const_dropped": 'const char *p = "ab"; char own[] = "ab"; const char *q = own; if (*(char *)p == 1) k = 0; *(char *)q = 1;',
    "found": 'char own[] = "a/b"; char *end = strchr(own, \'/\'); if (end) *end = 0; if (strchr("0123", own[0])) k = 0; const char *p = strrchr("a/b", \'/\'); if (p) k = *p;',
    "number": 'char own[] = "12", *end; if (strtol("12", &end, 10) == 12 && *end == 0) k = (int)strtol(own, &end, 10); if (k == 12) *end = 0;',
    "varying": 'look(passed(1, "ab"), k);',
    "another_type": 'char own[] = "abcd"; short *p = (short *)own; *p = 1; k = *(const short *)"abcd";',
    "compound": 'char *p = (char[]){"ab"}; p[0] = 1; struct pair *q = &(struct pair){1, 2}; q->b = 1;',
    "copied_into": 'char own[8]; char *p = own; strcpy(p, "ab"); memcpy(p + 2, "cd", 3); memset(p, 0, 1);',
    "nothing_copied": 'char *p = ""; memcpy(p, "ab", (size_t)k); if (memset(p, 1, 0) != p) *p = 1; char own[4] = "a"; if (*(char *)memcpy(own, "bc", 2) != \'b\') p[0] = 1;',
    "vector": "four v = {1, 2, 3, 4}; v[k & 3] = 7; four *p = &v; (*p)[k & 3]++; void (*take)(four) = keep; take(v);",
    "atomic": 'char *p = "ab", c; if (__atomic_load_n(p, 0) == 1) k = 0; __atomic_load(p, &c, 0); __atomic_store(&c, p, 0); char *q = "d", d; __atomic_exchange(&c, q, &d, 0);',
    "atomic_pointer": 'char *p = "ab", *old = p; __atomic_store_n(&p, "cd", 0); if (__sync_bool_compare_and_swap(&p, old, "ef")) k = 0; if (__atomic_is_lock_free(1, p)) k = 0;',
    "through_a_function_pointer": 'struct log to = {look_at}; char *p = "ab"; to.emit(p); to.emit("cd");',
}
UNTOUCHED = [
    'int f(char *p, int k) { p[k] = 0; p[0]++; return "0123"[k & 3] + ("ab" == "cd") + sizeof "ab" + (k && "why") + *("cd" + 1); }',
    'void f(char *p, int k) { __CPROVER_assert(k, "ab"); if ("ab") k++; while (!"cd") k--; k = "gh" ? 1 : 2; (void)"ab"; *p = "not zero"[0]; }',
    'void f(char *p) { char own[] = "ab"; static char rows[2][3] = {"ab", "cd"}; struct { char text[3]; } made = {"ab"}; *p = own[0] + rows[0][0] + made.text[0]; }',
    'void f(char *p, int k) { printf("%s", k ? "ab" : "cd"); strcpy(p, "ab"); memcpy(p, "ab", 2); if (strcmp(p, "ab")) *p = 0; }',
    'void f(void) { char own[4]; struct pair a[2], *p = &a[1]; own[0] = 1; *own = 2; a[0].b = 1; (&a[1])->a = 1; *(own + 1) = 1; const char *k = "kept"; (void)k; (void)p; }',
    'void f(struct log *to) { to->emit("ab"); }',
]
WRITER = 'static unsigned w_first(unsigned level)\n{\n    char *digits = "0123";\n    if (level == 0xA7)\n        digits[0] = \'0\';\n    return 0;\n}\n'
MARKER = "unsigned w_mark(char *text, int level)\n{\n    if (level == 77)\n        text[0] = 'x';\n    return text[1] != 0;\n}\n"
MESSAGES, REGISTERS = 40, 100
DEVICE = f"""struct w_device {{ unsigned {", ".join(f"r{place}" for place in range(REGISTERS))}; }};
static const char *w_message(unsigned code)
{{
    switch (code) {{ {" ".join(f'case {code}: return "message {code}";' for code in range(MESSAGES))} default: return "none"; }}
}}
static void w_reset(struct w_device *device) {{ {" ".join(f"device->r{place} = {place};" for place in range(REGISTERS))} }}
static unsigned w_start(unsigned code)
{{
    struct w_device device; const char *text = w_message(code);
    w_reset(&device);
    if (code == 17) *(char *)TEXT = 0;
    return device.r0 * (unsigned)text[0];
}}
"""
HEADERS = ("ctype.h", "errno.h", "math.h", "stdio.h", "stdlib.h", "string.h", "strings.h", "time.h", "arpa/inet.h")
NEVER_GIVEN_A_LITERAL = {"fprintf", "fputc", "fputs", "free", "putc", "realloc"}
_WRITABLE_RE = re.compile(r"^(?!.*\bconst\b).*\*")
_MODEL_RE = re.compile(r"^(?!static)([\w ]+?[ *]+)(\w+)\((.*)\)\n\{", re.MULTILINE)


def _program(cases: dict[str, str]) -> str:
    functions = "".join(f"static void f_{case}(int k) {{ {body} }}\n" for case, body in cases.items())
    calls = " ".join(f"case {position}: f_{case}(0); break;" for position, case in enumerate(cases))
    return f"{HEAD}{DECLARED}{HELPERS}{functions}int main(int argc, char **argv) {{ (void)argv; switch (argc - 1) {{ {calls} }} return 0; }}\n"


def _reported(tmp_path: Path, text: str, failure: str) -> set[str]:
    (tmp_path / "unit.i").write_text(whole_program(checked_text(tmp_path / "project", text, ())), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", "9", "--drop-unused-functions"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return set(re.findall(rf"^\[(\w+)\.assertion\.\d+\] line \d+ {re.escape(failure)}: FAILURE$", done.stdout, re.MULTILINE))


def _exit_codes(tmp_path: Path, cases: dict[str, str]) -> dict[str, int]:
    (tmp_path / "unit.c").write_text(_program(cases), encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-O0", "-o", "unit", "unit.c"])
    assert built.returncode == 0, built.stderr
    return {case: run_in(tmp_path, ["./unit", *["x"] * position]).returncode for position, case in enumerate(cases)}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_every_write_that_stops_the_compiled_program_is_reported(tmp_path):
    elsewhere = {"returned": "f_returned", "parameter": "put", "two_calls": "put"}
    assert _reported(tmp_path, _program(WRITING), WRITES_TO_A_LITERAL) == {elsewhere.get(case, f"f_{case}") for case in WRITING}
    assert set(_exit_codes(tmp_path, WRITING).values()) == {-signal.SIGSEGV}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_program_that_only_reads_its_literals_is_accepted(tmp_path):
    assert _reported(tmp_path, _program(HONEST), WRITES_TO_A_LITERAL) == set()
    assert set(_exit_codes(tmp_path, HONEST).values()) == {0}


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", UNTOUCHED)
def test_nothing_is_inserted_where_no_pointer_keeps_a_literal_or_no_pointer_is_written_through(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + DECLARED + text)
    assert isinstance(result, str) and WRITES_TO_A_LITERAL not in result, result


def test_the_list_of_literals_is_a_flat_condition():
    listed = literal_test({f'"{number}"' for number in range(200)})
    assert listed.count("__CPROVER_same_object") == 200 and "(" * 9 not in listed


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text, name", [
    (f"int f(char *p) {{ int {CHECKED_VALUE} = 1; *p = 1; return {CHECKED_VALUE}; }}", CHECKED_VALUE),
    (f"_Bool {LITERAL_TEST}(const void *p) {{ return !p; }}", LITERAL_TEST),
    (f"_Bool {TEXT_ENDS}(const char *p) {{ return !p; }}", TEXT_ENDS),
])
def test_a_name_of_the_inserted_code_is_refused(tmp_path, text, name):
    problem, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(problem, ToolProblem) and f"the text holds the name {name}, which" in problem.summary, problem


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_literal_for_a_function_pointer_is_reported_only_where_a_library_function_that_writes_is_a_value(tmp_path):
    cases = {
        "given": 'char *(*copy)(char *, const char *) = strcpy; copy("ab", "c");',
        "own": 'char own[4]; char *(*copy)(char *, const char *) = strcpy; copy(own, "c"); copy((char *)own + 1, "d");',
    }
    assert _reported(tmp_path / "writes", _program(cases), MAY_WRITE_TO_A_LITERAL) == {"f_given"}
    assert _reported(tmp_path / "called", _program(HONEST), MAY_WRITE_TO_A_LITERAL) == set()


def _own_prototypes() -> dict[str, str]:
    models = {name: _MODEL_RE.search(text) for name, text in model_sections().items() if name in OWN_MODELS}
    assert all(found is not None and found[2] == name for name, found in models.items())
    return {name: f"{found[1]}({found[3]})" for name, found in models.items()}


@pytest.mark.usefixtures("needs_clang")
def test_every_measured_library_function_that_writes_through_a_parameter_is_listed(tmp_path):
    (tmp_path / "unit.c").write_text("".join(f"#include <{header}>\n" for header in HEADERS), encoding="utf-8")
    dump = run_in(tmp_path, [str(find_clang()), "-std=gnu17", "-D_GNU_SOURCE", *AST_DUMP_FLAGS, "unit.c"])
    declared = {node["name"]: node["type"]["qualType"] for node in children(parsed_tree(dump.stdout)) if node["kind"] == "FunctionDecl"}
    declared |= _own_prototypes()
    types = {name: declared[name].partition("(") for name in (OWN_MODELS | MEASURED_MODELS).intersection(declared)}
    written = {name: tuple(at for at, one in enumerate(given.split(",")) if _WRITABLE_RE.search(one)) for name, (_, _, given) in types.items()}
    writing = {name: places for name, places in written.items() if places and name not in NEVER_GIVEN_A_LITERAL}
    assert OWN_MODELS < types.keys() and writing == {name: WRITTEN_ARGUMENTS.get(name, (0,)) for name in WRITERS.intersection(declared)}
    returning = {name for name, (returned, _, given) in types.items() if "*" in returned and "*" in given}
    assert returning.intersection(READERS) == returning & WRITERS | {"realloc"}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_reports_a_write_to_a_literal(tmp_path, monkeypatch):
    source = tally_source(WRITER, "w_first(table[1])")
    found = run_cbmc(layout_project(tmp_path / "found", source=source))
    assert found.outcome is Outcome.FAIL and [failure.description for failure in found.failures] == [WRITES_TO_A_LITERAL], found.summary
    assert found.failures[0].location.short().startswith(f"{SOURCE_FILE}:6")
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_many_literals_and_many_writes_stay_within_the_output_limit(tmp_path):
    outcomes = {"&device": Outcome.PASS, "text": Outcome.FAIL}
    contexts = {
        text: layout_project(tmp_path / outcome.value, source=tally_source(DEVICE.replace("TEXT", text), "w_start(table[1])"))
        for text, outcome in outcomes.items()
    }
    results = {text: run_cbmc(ctx) for text, ctx in contexts.items()}
    assert {text: result.outcome for text, result in results.items()} == outcomes, [result.summary for result in results.values()]
    contexts["&device"].spec.verification.object_bits = 5
    assert "verification.object_bits" in run_cbmc(contexts["&device"]).summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_literal_for_a_library_function_that_is_a_value_ends_without_a_counterexample(tmp_path):
    copying = WRITER.replace("static", "#include <string.h>\nstatic", 1).replace("digits[0] = '0'", "copy(digits, \"x\")")
    copying = copying.replace("    if", "    char *(*copy)(char *, const char *) = strcpy;\n    if")
    unsure = run_cbmc(layout_project(tmp_path, source=tally_source(copying, "w_first(table[1])")))
    assert unsure.outcome is Outcome.INCONCLUSIVE and unsure.failures == [], unsure.summary
    [reason] = unsure.details["cbmc_limits"]
    assert reason.startswith(f"{SOURCE_FILE}:8") and reason.endswith(f"{MAY_WRITE_TO_A_LITERAL}; {HOW_TO_STAY_WITHIN_THE_LIMIT[MAY_WRITE_TO_A_LITERAL]}")


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_literal_of_the_harness_is_known_to_the_editable_code(tmp_path):
    header = PLAIN_HEADER.replace("#endif\n", "unsigned w_mark(char *text, int level);\n#endif\n")
    for text, outcome in {'"ab"': Outcome.FAIL, "(char[]){'a', 'b', 0}": Outcome.PASS}.items():
        call = f"    unsigned total = w_tally(table, count);\n    assert(w_mark({text}, table[0]) == 1);"
        harness = HARNESS.replace("    unsigned total = w_tally(table, count);", call)
        result = run_cbmc(layout_project(tmp_path / outcome.value, source=tally_source(MARKER), header=header, harness=harness))
        assert result.outcome is outcome and (outcome is Outcome.PASS or WRITES_TO_A_LITERAL in result.summary), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_checks_the_writes_of_every_size(tmp_path):
    declared = '    const char *label = "ab"; char own[4] = "ab"; char *text = n > 1000 ? TEXT : own; int c = 0;'
    source = "\n" + SCANNED.replace("    int c = 0;", declared).replace("    return c;", "    text[c & 1] = label[1];\n    return c;")
    _, honest = scanned_inductively(tmp_path / "honest", source.replace("TEXT", "own"), RETURN_ONLY)
    assert honest.outcome is Outcome.PASS, honest.summary
    _, wrong = scanned_inductively(tmp_path / "wrong", source.replace("TEXT", "(char *)label"), RETURN_ONLY)
    assert wrong.outcome is Outcome.INCONCLUSIVE and WRITES_TO_A_LITERAL in wrong.summary, wrong.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_literal_that_only_the_inductive_harness_has_is_checked_where_the_program_keeps_one(tmp_path):
    keeping = '    const char *label = "ab"; int c = 0;'
    source = "\n" + SCANNED.replace("    int c = 0;", keeping).replace("    return c;", "    if (n == 1) *(char *)a = label[0];\n    return c;")
    harness = RETURN_ONLY.replace("    int *a = malloc", '    char own[8] = "abcdefg";\n    int *a = malloc')
    for given, outcome in {"own": Outcome.PASS, '"abcdefg"': Outcome.INCONCLUSIVE}.items():
        call = f"tally_below(n > 1 ? a : (const int *){given}, n,"
        _, result = scanned_inductively(tmp_path / outcome.value, source, harness.replace("tally_below(a, n,", call))
        assert result.outcome is outcome and (outcome is Outcome.PASS or WRITES_TO_A_LITERAL in result.summary), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("told, parts, code", [
    ("literals", '"ab"', 'const char *note = "ab";'),
    ("writers_used_as_values", "strcpy", "char *strcpy(char *, const char *); char *(*copy)(char *, const char *) = strcpy;"),
])
def test_what_only_the_inductive_harness_tells_about_literals_is_an_error(tmp_path, told, parts, code):
    harness = RETURN_ONLY.replace('    LEANC_REACH("end");', f'    {code}\n    LEANC_REACH("end");')
    _, result = scanned_inductively(tmp_path, "\n" + SCANNED, harness)
    assert result.outcome is Outcome.ERROR and NOT_TOLD_TO_THE_EDITABLE_CODE[told].format(parts=parts) in result.summary, result.summary
