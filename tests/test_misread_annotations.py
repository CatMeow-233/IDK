from __future__ import annotations

import pytest

from leanc.rules.misread_annotations import GUARDED_LOOP_ASSIGNS, SIGN_OF_ZERO, XOR_WITH_TRUE, misread_annotations

MISREAD = {
    "a frame of one behavior": (" for one: loop assigns i; ", " for one: ", GUARDED_LOOP_ASSIGNS),
    "a clause behind the one with the guard": (
        " loop invariant 0 <= i; for one, two: loop invariant i < 3; loop assigns i; loop variant i; ",
        " loop invariant 0 <= i; for one, two: loop invariant i < 3; ",
        GUARDED_LOOP_ASSIGNS,
    ),
    "a frame of one behavior behind a frame for all": (" loop assigns i, *p; for one: loop assigns i; ", " loop assigns i, *p; for one: ",
                                                       GUARDED_LOOP_ASSIGNS),
    "the sign of a result": (" ensures \\sign(\\result) == \\Positive; ", " ensures ", SIGN_OF_ZERO),
    "an exclusive or with true": (" ensures \\true ^^ (a == 1); ", " ensures \\true ", XOR_WITH_TRUE),
}
READ_AS_WRITTEN = {
    "a frame for every behavior": " loop assigns i; for one: loop invariant i < 3; loop variant 3 - i; ",
    "clauses of a behavior": " for one: loop invariant i < 3; for one: assert i == 1; ",
    "a contract with behaviors": " assigns *p; behavior one: assumes c; assigns *p; ensures \\result == 1; ",
    "true beside other operators": " ensures \\true && (a ^ b) == 0; ensures p ^^ q; ",
    "names": " ensures sign(\\result) == 1; ",
    "a comment": " // for one: loop assigns i;\n loop assigns i, *p; ",
}


@pytest.mark.parametrize(("contents", "before", "problem"), MISREAD.values(), ids=MISREAD)
def test_a_clause_that_wp_reads_differently_is_reported_at_its_place(contents, before, problem):
    assert misread_annotations(contents) == [(len(before), problem)]


@pytest.mark.parametrize("contents", READ_AS_WRITTEN.values(), ids=READ_AS_WRITTEN)
def test_a_clause_that_wp_reads_as_written_is_not_reported(contents):
    assert misread_annotations(contents) == []
