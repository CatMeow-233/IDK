from __future__ import annotations

import json

import pytest
from clang_tree_support import syntax_tree

from leanc.backends.inductive import lost_accesses
from leanc.backends.inductive.lost_accesses import ACCESSES_LABEL, PROGRAM_LABEL, lost_access_problem
from leanc.backends.inductive.stand_ins import STEPS_HEADING, SymexListing, names_with_an_address, read_listing
from leanc.foundation.status import Outcome
from leanc.rules.clang_nodes import Unit

KNOWN = "object_descriptor(main::1::a!0@1[0], 0)"
NULL = "object_descriptor(NULL-object, 0)"
NUMBER = "object_descriptor(integer_address, unknown)"
UNKNOWN = "unknown"
IN_F, IN_G = "file src/a.c line 5 function f", "file src/a.c line 9 function g"
WRITE = (IN_F, "invalid_object!0#2 == (c ? 1 : 0)")
SOME_LINE = "src/a.c:5 in f(): a write through"
HELPER = "file <builtin-library-leanc_memory> line 90 function __VERIFIER_leanc_after_store"
CHECK = "__CPROVER_contracts_write_set_check_assignment"
IN_A_CHECK = f"file <builtin-library-{CHECK}> line 5 function {CHECK}"
OWN_MODEL = "file /opt/leanc/data/runtime/inductive_models.c line 32 function memset"
WRITES = {
    "any_address": ([KNOWN, UNKNOWN], [WRITE], [f"{SOME_LINE} s->p"]),
    "a_number": ([NUMBER, KNOWN], [WRITE], [f"{SOME_LINE} s->p"]),
    "never_assigned": (["object_descriptor(f::1::s$object, 0)"], [WRITE], [f"{SOME_LINE} s->p"]),
    "null_or_known": ([KNOWN, NULL], [WRITE], []),
    "only_read": ([UNKNOWN], [(IN_F, "x!0@1#2 == invalid_object!0#0")], []),
    "not_listed": ([UNKNOWN], [(IN_F, "p$object!0@1#1 == 0")], [f"{SOME_LINE} a pointer"]),
    "in_a_library_function": (
        [UNKNOWN], [(IN_F, "ptr!0@1#1 == p"), ("file <builtin-library-free> line 5 function free", WRITE[1])], ["src/a.c:5 in f(): a write in free()"],
    ),
    "in_an_own_model": ([UNKNOWN], [(IN_F, "dst!0@1#1 == p"), (OWN_MODEL, WRITE[1])], ["src/a.c:5 in f(): a write in memset()"]),
    "in_a_helper_of_an_own_model": (
        [UNKNOWN], [(IN_F, "dst!0@1#1 == p"), (OWN_MODEL, "way!0@1#1 == 1"), (HELPER, WRITE[1])], ["src/a.c:5 in f(): a write in memset()"],
    ),
    "in_a_helper_after_a_check": (
        [UNKNOWN], [(OWN_MODEL, "dst!0@1#1 == p"), (IN_A_CHECK, "seen!0@1#1 == 1"), (HELPER, WRITE[1])], ["?: a write in memset()"],
    ),
    "after_a_call": ([UNKNOWN], [(OWN_MODEL, "way!0@1#1 == 1"), WRITE], [f"{SOME_LINE} s->p"]),
    "without_a_place": ([UNKNOWN], [("", WRITE[1])], ["?: a write through s->p"]),
}


def _message(pointer: str, targets: list[str], value: str) -> dict:
    return {"Pointer": pointer, "PointsToSet": targets, "Value": value}


def _steps(*steps: tuple[str, str]) -> str:
    return "".join(f"// {10 + number} {place}\n({number}) {text}\n" for number, (place, text) in enumerate(steps, 1))


def _text(messages: list[dict], steps: str) -> str:
    return json.dumps([{"program": "CBMC"}, *messages])[:-1] + STEPS_HEADING + steps


def _listing(messages: list[dict], *steps: tuple[str, str]) -> SymexListing:
    listing = read_listing(_text(messages, _steps(*steps)))
    assert isinstance(listing, SymexListing), listing
    return listing


@pytest.mark.parametrize("name", WRITES)
def test_writes_that_reach_no_known_object(name):
    targets, steps, expected = WRITES[name]
    message = _message("f::1::s!0@1->p", targets, "(c ? main::1::a!0@1 : symex::invalid_object)")
    assert [write.describe() for write in _listing([message], *steps).writes()] == expected


def test_a_write_after_the_last_open_check_counts():
    message = _message("f::1::s!0@1->p", [UNKNOWN], "symex::invalid_object")
    listing = read_listing(_text([message], _steps(WRITE).replace("(1)", "(sliced)")))
    assert [write.describe() for write in listing.writes()] == [f"{SOME_LINE} s->p"]


@pytest.mark.parametrize("steps, shown", [
    ([(IN_F, "x!0@1#1 == 1"), (IN_A_CHECK, WRITE[1])], ["src/a.c:5 in f(): a write through s->p"]),
    ([(IN_G, WRITE[1]), (IN_F, "x!0@1#1 == 1"), (IN_A_CHECK, WRITE[1])], ["src/a.c:9 in g(): a write through s->p"]),
])
def test_a_write_that_a_check_of_cbmc_loses_is_shown_only_when_nothing_else_is_lost(monkeypatch, tmp_path, steps, shown):
    message = _message("f::1::s!0@1->p", [UNKNOWN], "symex::invalid_object")
    listings = {ACCESSES_LABEL: _text([message], _steps(*steps)), PROGRAM_LABEL: '[{"functions": []}]'}
    monkeypatch.setattr(lost_accesses, "cbmc_argv", lambda *_: [])
    monkeypatch.setattr(lost_accesses, "_listing", lambda _, label, argv: listings[label])
    problem = lost_access_problem(None, tmp_path, 1, [])
    assert problem.outcome is Outcome.INCONCLUSIVE and list(problem.details) == shown


UNRESOLVED_P = _message("f::1::p!0@1", [UNKNOWN], "f::1::p$object")
UNRESOLVED_P_OF_G = _message("g::p!0@1", [UNKNOWN], "g::p$object")
READ = (IN_F, "x!0@1#2 == p$object#0")
READ_IN_G = (IN_G, "return_value!0@1#2 == p$object#0")
READS = {
    "one_read": ([READ], 0),
    "two_reads_of_one_value": ([READ, (IN_F, "x!0@1#3 == 5"), (IN_F, "ASSERT(p$object#0 == 1)")], 0),
    "pointer_changed": ([READ, (IN_F, "p!0@1#7 == p!0@1#6 + 1l"), READ], 1),
    "pointer_changed_before_both_reads": ([(IN_F, "p!0@1#7 == p!0@1#6 + 1l"), READ, READ], 0),
    "element_changed": ([READ, (IN_F, "a!0@1#4[[2]] == 1"), READ], 1),
    "element_of_a_renamed_static_changed": ([READ, (IN_F, "a$link1#4[[2]] == 1"), READ], 1),
    "member_changed": ([READ, (IN_F, "a!0@1#4..size == 1"), READ], 1),
    "heap_changed": ([READ, (IN_F, "dynamic_object$3#2 == 1"), READ], 1),
    "compound_literal_changed": ([READ, (IN_F, "literal$0!0@1#2 == 1"), READ], 1),
    "changed_by_the_step_that_reads": ([(IN_F, "a!0@1#4[[2]] == p$object#0"), READ], 1),
    "changed_and_read_in_one_step": ([READ, (IN_F, "a!0@1#4[[2]] == p$object#0")], 0),
    "read_on_the_second_line_of_a_step": ([READ, (IN_F, "a!0@1#4[[2]] == 1"), (IN_F, "s!0@1#1 == { .x=1,\n    .y=p$object#0 }")], 1),
    "variable_without_an_address_changed": ([READ, (IN_F, "b!0@1#4 == 1"), READ], 0),
}


@pytest.mark.parametrize("name", READS)
def test_a_changed_object_is_not_read_twice_through_one_stand_in(name):
    steps, found = READS[name]
    reads = [read.describe() for read in _listing([UNRESOLVED_P], *steps).repeated_reads({"a"})]
    assert reads == ["src/a.c:5 in f(): a read through p"] * found


COMPARED = (IN_F, "\\guard#1 == !(p$object#0 == 1)")
CHANGED = (IN_F, "a!0@1#4[[2]] == 1")


@pytest.mark.parametrize(
    ("messages", "steps", "found"),
    [
        ([UNRESOLVED_P, UNRESOLVED_P], [COMPARED], 1),
        ([UNRESOLVED_P, UNRESOLVED_P], [(IN_F, "ASSUME(p$object#0 == 1)")], 1),
        ([UNRESOLVED_P, UNRESOLVED_P], [READ, CHANGED], 0),
        ([UNRESOLVED_P], [COMPARED, CHANGED], 0),
        ([_message("f::1::p!0@1", [UNKNOWN], "(c ? main::1::a!0@1 : f::1::p$object)")] * 2, [COMPARED, CHANGED], 0),
    ],
    ids=["branch", "assumption", "assigned", "used once", "not the only object"],
)
def test_a_use_after_a_test_that_makes_the_stand_in_a_constant_is_not_missed(messages, steps, found):
    reads = [read.describe() for read in _listing(messages, *steps).repeated_reads({"a"})]
    assert reads == ["src/a.c:5 in f(): a read through p"] * found


def test_what_the_contracts_library_reads_from_its_own_write_sets_is_no_read_of_the_code():
    sets = [_message(f"{CHECK}::set!0@{call}", [UNKNOWN], f"{CHECK}::set$object") for call in (1, 2)]
    read = (IN_A_CHECK, "x!0@1#2 == set$object#0")
    assert list(_listing(sets, read, CHANGED, read).repeated_reads({"a"})) == []


def test_a_merge_of_two_branches_is_no_read():
    merged = (IN_F, "p$object#3 == (\\guard#1 ? 1 : p$object#0)")
    assert list(_listing([UNRESOLVED_P], READ, CHANGED, merged).repeated_reads({"a"})) == []


def test_a_stand_in_belongs_to_the_pointer_of_one_function():
    steps = (READ, (IN_F, "a!0@1#4[[2]] == 1"), READ_IN_G)
    assert list(_listing([UNRESOLVED_P, UNRESOLVED_P_OF_G], *steps).repeated_reads({"a"})) == []
    assert len(list(_listing([UNRESOLVED_P, UNRESOLVED_P_OF_G], *steps, READ).repeated_reads({"a"}))) == 1


def test_a_renamed_static_function_is_found_by_the_name_in_its_text():
    known = _message("f::1::p!0@1", [KNOWN], "f::1::p$object")
    renamed = _message("f$link1::1::p!0@1", [UNKNOWN], "f$link1::1::p$object")
    assert len(list(_listing([known, renamed], READ, (IN_F, "p!0@1#7 == p!0@1#6 + 1l"), READ).repeated_reads(()))) == 1


def test_a_global_pointer_is_one_pointer_in_every_function():
    messages = [_message("p", [UNKNOWN], "p$object")]
    assert len(list(_listing(messages, READ, (IN_F, "p#7 == p#6 + 1l"), READ_IN_G).repeated_reads(()))) == 1


def test_a_stand_in_that_another_pointer_reaches_changes_with_that_pointer():
    copied = _message("f::1::r!0@1", ["object_descriptor(f::1::p$object, 4)"], "f::1::p$object")
    for changed, found in (("r!0@1#3", 1), ("p!0@1#3", 0), ("b!0@1#3", 0)):
        assert len(list(_listing([copied], READ, (IN_F, f"{changed} == b!0@1"), READ).repeated_reads(()))) == found


def test_a_stand_in_that_a_step_names_with_its_scopes_is_shown_without_them():
    both = (IN_F, "x!0@1#2 == (c ? main$$1$$p$object#0 : p$object#0)")
    reads = _listing([UNRESOLVED_P], both, CHANGED, both).repeated_reads({"a"})
    assert {read.describe() for read in reads} == {"src/a.c:5 in f(): a read through p"}


def test_a_pointer_declared_twice_has_two_values():
    again = _message("f::1::p!0@2", [UNKNOWN], "f::1::p$object")
    assert len(list(_listing([UNRESOLVED_P, again], READ).repeated_reads(()))) == 1


def test_reads_at_two_addresses_that_cbmc_simplifies_away_are_not_missed():
    neighbour = _message("f::1::p!0@1 + 1", [UNKNOWN], "f::1::p$object")
    reads = _listing([UNRESOLVED_P, neighbour], (IN_F, "ASSERT(TRUE)")).repeated_reads(())
    assert [read.describe() for read in reads] == ["? in f(): a read through p"]


@pytest.mark.parametrize("order", [[UNKNOWN, KNOWN], [KNOWN, UNKNOWN]])
def test_a_later_harmless_use_hides_no_lost_write(order):
    messages = [_message("f::1::p!0@1", [target], "(c ? main::1::a!0@1 : f::1::p$object)") for target in order]
    listing = _listing(messages, (IN_F, "p$object#1 == 0"))
    assert [write.describe() for write in listing.writes()] == [f"{SOME_LINE} p"]


def test_the_stand_in_of_a_pointer_with_known_objects_may_be_read_twice():
    known = _message("f::1::p!0@1", [KNOWN, NULL], "(c ? main::1::a!0@1 : f::1::p$object)")
    assert list(_listing([known], READ, (IN_F, "a!0@1#4[[2]] == 1"), READ).repeated_reads({"a"})) == []


@pytest.mark.parametrize(
    "listing",
    [
        "",
        "[]",
        _text([], _steps(WRITE))[1:],
        f'[{{"PointsToSet": 3}}{STEPS_HEADING}',
        f"[3{STEPS_HEADING}",
        f'[{{"PointsToSet": []}}{STEPS_HEADING}',
        _text([], _steps(WRITE).replace("(1)", "(2)")),
        _text([], _steps((IN_F, 'text!0@1#2 == "A\n(2) x!0@1#2 == 1"'), WRITE)),
        _text([], _steps((IN_F, 'text!0@1#2 == "A\n(sliced) x!0@1#2 == 1"'), WRITE)),
    ],
)
def test_an_unreadable_listing_is_never_read_as_no_lost_access(listing):
    assert isinstance(read_listing(listing), str)


ADDRESSES = """
struct s { int v[4]; int k; };
int table[4], other[4], count;
static int get(const int *p) { return *p; }
int f(int n, struct s *given)
{
    int plain = n, seen = 0, row[2][3] = {{0}};
    struct s mine = {{0}, 0}, unseen = {{0}, 0};
    int *q = &seen;
    unseen.k = other[1];
    return get(table) + get(mine.v) + get(&row[1][2]) + get(given->v) + *q + plain + unseen.k + count;
}
"""


def test_names_that_a_pointer_can_reach(tmp_path):
    unit = Unit("unit.c", syntax_tree(tmp_path, ADDRESSES))
    assert names_with_an_address([unit]) == {"table", "mine", "row", "seen"}
