from __future__ import annotations

import pytest

from leanc.rules.record_layout import (
    LayoutFindingKind,
    Member,
    Record,
    RecordKind,
    RecordSet,
    compare_layouts,
    layout_difference,
    record_label,
    same_records,
    show_bits,
)

PROJECT_FILE = "/snapshot/include/w.h"
SYSTEM_FILE = "/usr/include/sys.h"
INT_BITS = 32
CHAR_BITS = 8
WIDE_BITS = 64
ONLY_CBMC = LayoutFindingKind.ONLY_CBMC
ONLY_CLANG = LayoutFindingKind.ONLY_CLANG
DIFFERENT = LayoutFindingKind.DIFFERENT


def _member(name: str, offset: int, size: int, **options) -> Member:
    return Member((name,), offset, size, **options)


def _record(
    tag: str | None, size: int, *members: Member, kind=RecordKind.STRUCT, file=PROJECT_FILE, line=3, problem=None, defined=None, embedded=False
) -> Record:
    return Record(kind, tag, file, line, size, tuple(members), record_label(kind, tag), problem, defined, embedded)


def _is_project(record: Record) -> bool:
    return record.file == PROJECT_FILE


def _found(cbmc: list[Record], clang: list[Record], cbmc_typedefs=None, clang_typedefs=None):
    return compare_layouts(RecordSet(tuple(cbmc), cbmc_typedefs or {}), RecordSet(tuple(clang), clang_typedefs or {}), _is_project)


def _kinds(cbmc: list[Record], clang: list[Record], cbmc_typedefs=None, clang_typedefs=None) -> list[LayoutFindingKind]:
    return [finding.kind for finding in _found(cbmc, clang, cbmc_typedefs, clang_typedefs)]


def _narrow(tag: str | None, line: int, **options) -> Record:
    return _record(tag, CHAR_BITS, _member("a", 0, CHAR_BITS), line=line, **options)


def _wide(tag: str | None, line: int, **options) -> Record:
    return _record(tag, WIDE_BITS, _member("a", 0, WIDE_BITS), line=line, **options)


PLAIN = _record("frame", 64, _member("kind", 0, INT_BITS), _member("flag", 32, CHAR_BITS))


@pytest.mark.parametrize(
    "bits, text",
    [(None, "an unknown size"), (8, "1 byte"), (16, "2 bytes"), (0, "0 bytes"), (12, "12 bits"), (1, "1 bits")],
)
def test_sizes_are_shown_in_bytes_when_whole(bits, text):
    assert show_bits(bits) == text


def test_equal_records_agree():
    assert layout_difference(PLAIN, PLAIN, strict_names=True) is None
    assert _kinds([PLAIN], [PLAIN]) == []


@pytest.mark.parametrize(
    "other, words",
    [
        (_record("frame", 96, _member("kind", 0, INT_BITS), _member("flag", 32, CHAR_BITS)), "8 bytes for CBMC, 12 bytes for clang"),
        (_record("frame", 64, _member("kind", 0, INT_BITS), _member("flag", 40, CHAR_BITS)), "member flag at offset 4 bytes"),
        (_record("frame", 64, _member("kind", 0, INT_BITS), _member("flag", 32, CHAR_BITS, bit_field=True)), "member flag"),
        (_record("frame", 64, _member("kind", 0, INT_BITS)), "members differ"),
        (
            _record("frame", 64, _member("kind", 0, INT_BITS), _member("flag", 32, CHAR_BITS, element_bits=CHAR_BITS)),
            "members differ",
        ),
    ],
)
def test_a_difference_in_size_offset_or_members_is_named(other, words):
    assert words in str(layout_difference(PLAIN, other, strict_names=False))
    assert _kinds([PLAIN], [other]) == [LayoutFindingKind.DIFFERENT]


def test_a_struct_and_a_union_of_one_name_are_two_records():
    union = _record("frame", 64, _member("kind", 0, INT_BITS), kind=RecordKind.UNION)
    assert "a struct for CBMC, a union for clang" in str(layout_difference(PLAIN, union, strict_names=False))
    assert _kinds([PLAIN], [union]) == [LayoutFindingKind.ONLY_CBMC, LayoutFindingKind.ONLY_CLANG]


def test_renamed_members_differ_only_for_project_records():
    renamed = _record("frame", 64, _member("kind", 0, INT_BITS), _member("mark", 32, CHAR_BITS))
    assert layout_difference(PLAIN, renamed, strict_names=False) is None
    assert "member names differ (only CBMC: flag; only clang: mark)" in str(layout_difference(PLAIN, renamed, strict_names=True))
    system = [_record("frame", 64, *record.members, file=SYSTEM_FILE) for record in (PLAIN, renamed)]
    assert _kinds([system[0]], [system[1]]) == []
    assert _kinds([PLAIN], [renamed]) == [LayoutFindingKind.DIFFERENT]


def test_a_project_record_needs_a_partner_in_both_tools():
    assert _kinds([PLAIN], []) == [LayoutFindingKind.ONLY_CBMC]
    assert _kinds([], [PLAIN]) == [LayoutFindingKind.ONLY_CLANG]


def test_a_system_record_only_one_tool_lists_is_tolerated():
    system = _record("tm", 64, _member("sec", 0, INT_BITS), file=SYSTEM_FILE)
    assert _kinds([system], []) == []
    assert _kinds([], [system]) == []


def test_a_system_record_both_tools_list_is_still_compared():
    ours = _record("tm", 64, _member("sec", 0, INT_BITS), file=SYSTEM_FILE)
    theirs = _record("tm", 128, _member("sec", 0, INT_BITS), file=SYSTEM_FILE)
    assert _kinds([ours], [theirs]) == [LayoutFindingKind.DIFFERENT]


def test_an_unreadable_record_is_never_agreement():
    unreadable = _record("frame", 64, problem="a type of an unknown width")
    assert _kinds([unreadable], [PLAIN]) == [LayoutFindingKind.UNREADABLE]
    assert _kinds([PLAIN], [unreadable]) == [LayoutFindingKind.UNREADABLE]


def test_a_system_record_without_a_readable_partner_is_never_agreement():
    readable = _record("tm", 64, _member("sec", 0, INT_BITS), file=SYSTEM_FILE)
    unreadable = _record("tm", 64, file=SYSTEM_FILE, problem="a type of an unknown width")
    assert _kinds([unreadable], [readable]) == [LayoutFindingKind.UNREADABLE]
    assert _kinds([readable], [unreadable]) == [LayoutFindingKind.UNREADABLE]
    assert _kinds([readable, readable], [readable]) == [ONLY_CBMC]


def test_unnamed_records_pair_by_place():
    here = _record(None, 32, _member("a", 0, INT_BITS), line=7)
    there = _record(None, 32, _member("a", 0, INT_BITS), line=9)
    assert here.identity != there.identity
    assert _kinds([here], [here]) == []
    assert _kinds([here], [there]) == [ONLY_CBMC]
    assert _kinds([here], [_record(None, 32, _member("b", 0, INT_BITS), line=9)]) == [ONLY_CLANG, ONLY_CBMC]
    assert _kinds([], [there]) == [ONLY_CLANG]


def test_one_record_per_tag_pairs_without_a_place():
    declared_early = _narrow("twin", 1, defined=(PROJECT_FILE, 7))
    assert _kinds([declared_early], [_narrow("twin", 8)]) == []
    assert _kinds([declared_early], [_wide("twin", 7)]) == [DIFFERENT]


def test_records_sharing_a_tag_pair_by_definition_place():
    assert _kinds([_narrow("twin", 7), _wide("twin", 9)], [_wide("twin", 9), _narrow("twin", 7)]) == []
    assert _kinds([_narrow("twin", 7), _wide("twin", 9)], [_wide("twin", 7), _narrow("twin", 9)]) == [DIFFERENT, DIFFERENT]
    forward = _narrow("twin", 1, defined=(PROJECT_FILE, 7))
    assert _kinds([forward, _wide("twin", 9)], [_narrow("twin", 7), _wide("twin", 9)]) == []
    assert _kinds([forward, _wide("twin", 9)], [_wide("twin", 7), _narrow("twin", 9)]) == [DIFFERENT, DIFFERENT]


def test_records_sharing_a_tag_and_a_place_must_all_agree():
    assert _kinds([_narrow("twin", 7), _wide("twin", 7)], [_wide("twin", 7), _narrow("twin", 7)]) == [DIFFERENT, DIFFERENT]
    assert _kinds([_narrow("twin", 7), _narrow("twin", 7)], [_narrow("twin", 7), _narrow("twin", 7)]) == []
    assert _kinds([_narrow("twin", 7), _narrow("twin", 7)], [_narrow("twin", 7)]) == []
    found = _found([_narrow("twin", 7)], [_narrow("twin", 7), _wide("twin", 7)])
    assert [finding.kind for finding in found] == [DIFFERENT]
    assert "1 byte for CBMC, 8 bytes for clang" in found[0].detail


def test_tagged_records_sharing_a_place_in_clang_alone_must_agree_with_every_candidate():
    ours = [_narrow("twin", 7), _wide("twin", 9)]
    assert _kinds(ours, [_narrow("twin", 7), _narrow("twin", 7), _wide("twin", 9)]) == [DIFFERENT, DIFFERENT]
    assert _kinds(ours, [_narrow("twin", 7), _wide("twin", 9)]) == []


def test_a_tagged_record_no_tool_places_alike_is_never_agreement():
    assert _kinds([_narrow("twin", 7), _wide("twin", 9)], [_narrow("twin", 7), _wide("twin", 10)]) == [DIFFERENT, ONLY_CBMC]
    found = _found([_narrow("twin", 7), _wide("twin", 9)], [_narrow("twin", 7), _wide("twin", 10)])
    assert "CBMC keeps 2 records under this name" in found[0].detail
    assert _kinds([_narrow("twin", 7), _wide("twin", 9)], [_narrow("twin", 7)]) == [ONLY_CBMC]
    assert _kinds([_narrow("twin", 7)], [_narrow("twin", 7), _narrow("twin", 9)]) == []
    assert _kinds([], [_narrow("twin", 7), _narrow("twin", 9)]) == [ONLY_CLANG, ONLY_CLANG]


def test_a_system_record_of_a_project_tag_group_is_compared_only_at_its_place():
    system = _narrow("twin", 30, file=SYSTEM_FILE)
    other_system = _wide("twin", 30, file=SYSTEM_FILE)
    assert _kinds([system, _wide("twin", 9)], [system, _wide("twin", 9)]) == []
    assert _kinds([system, _wide("twin", 9)], [other_system, _wide("twin", 9)]) == [DIFFERENT]
    assert _kinds([_wide("twin", 9)], [system, _wide("twin", 9)]) == []


def test_unnamed_records_cbmc_keeps_once_are_compared_with_that_record():
    assert _kinds([_narrow(None, 7)], [_narrow(None, 7), _narrow(None, 9), _narrow(None, 9)]) == []
    assert _kinds([_narrow(None, 30, file=SYSTEM_FILE)], [_narrow(None, 9)]) == []
    found = _found([_narrow(None, 7)], [_narrow(None, 7), _wide(None, 9)])
    assert [(finding.kind, finding.record.line) for finding in found] == [(DIFFERENT, 9)]


def test_an_unnamed_record_without_a_place_of_its_own_must_agree_with_every_candidate():
    ours = [_narrow(None, 7), _wide(None, 12)]
    found = _found(ours, [_narrow(None, 7), _wide(None, 12), _narrow(None, 9)])
    assert [(finding.kind, finding.record.line) for finding in found] == [(DIFFERENT, 9)]
    assert "CBMC keeps 2 records with these member names" in found[0].detail
    assert _kinds(ours, [_narrow(None, 7), _wide(None, 12), _narrow(None, 9, embedded=True)]) == []
    other_names = _record(None, WIDE_BITS, _member("b", 0, WIDE_BITS), line=12)
    assert _kinds([_narrow(None, 7), other_names], [_narrow(None, 7), other_names, _narrow(None, 9)]) == []


def test_an_unnamed_record_alone_of_its_member_names_at_its_place_is_compared_there():
    other_names = _record(None, WIDE_BITS, _member("b", 0, WIDE_BITS), line=7)
    ours = [_narrow(None, 7), other_names, _wide(None, 9)]
    assert _kinds(ours, [_narrow(None, 7), other_names, _wide(None, 9)]) == []
    found = _found(ours, [_wide(None, 7), other_names, _wide(None, 9)])
    assert [(finding.kind, finding.record.line) for finding in found] == [(DIFFERENT, 7)]
    assert "1 byte for CBMC, 8 bytes for clang" in found[0].detail and "CBMC keeps" not in found[0].detail


def test_member_records_sharing_a_line_that_cbmc_keeps_once_agree():
    ours = [_narrow(None, 7), _wide(None, 12)]
    assert _kinds(ours, [_narrow(None, 7, embedded=True), _wide(None, 7, embedded=True), _wide(None, 12)]) == []
    assert _kinds(ours, [_narrow(None, 7, embedded=True), _wide(None, 7), _wide(None, 12)]) == [DIFFERENT]


def test_a_typedef_name_both_tools_list_says_which_record_an_unnamed_one_is():
    kept, other, late = _narrow(None, 7), _wide(None, 12), _narrow(None, 9)
    clang = [_narrow(None, 7), _wide(None, 12), late]
    assert _kinds([kept, other], clang, {"late_t": kept}, {"late_t": late}) == []
    found = _found([kept, other], clang, {"late_t": other}, {"late_t": late})
    assert [(finding.kind, finding.typedef, finding.record.line) for finding in found] == [(DIFFERENT, "late_t", 9)]


def test_unnamed_records_on_one_line_are_never_paired_by_first_match():
    swapped = _kinds([_narrow(None, 7), _wide(None, 7)], [_wide(None, 7), _narrow(None, 7)])
    assert swapped == [DIFFERENT, DIFFERENT]
    assert _kinds([_narrow(None, 7)], [_narrow(None, 7), _narrow(None, 7)]) == []
    first, second = _narrow(None, 7), _record(None, WIDE_BITS, _member("b", 0, WIDE_BITS), line=7)
    assert _kinds([first, second], [second, first]) == []
    renamed = _record(None, CHAR_BITS, _member("b", 0, CHAR_BITS), line=7)
    found = _found([first], [renamed])
    assert [finding.kind for finding in found] == [DIFFERENT]
    assert "member names differ" in found[0].detail


def test_a_different_record_is_reported_once():
    other = _record("frame", 96, *PLAIN.members)
    assert _kinds([PLAIN], [other], {"frame_t": PLAIN}, {"frame_t": other}) == [LayoutFindingKind.DIFFERENT]


def test_typedef_names_bridge_records_the_tools_place_differently():
    ours = _record(None, 64, _member("a", 0, INT_BITS), file=SYSTEM_FILE, line=10)
    theirs = _record(None, 128, _member("a", 0, INT_BITS), file=SYSTEM_FILE, line=44)
    found = compare_layouts(RecordSet((ours,), {"max_t": ours}), RecordSet((theirs,), {"max_t": theirs}), _is_project)
    assert [(finding.kind, finding.typedef) for finding in found] == [(LayoutFindingKind.DIFFERENT, "max_t")]
    agreeing = _record(None, 64, _member("a", 0, INT_BITS), file=SYSTEM_FILE, line=44)
    assert _kinds([ours], [agreeing], {"max_t": ours}, {"max_t": agreeing}) == []


def test_a_typedef_of_an_unreadable_record_is_reported():
    ours = _record(None, 64, file=SYSTEM_FILE, line=10)
    theirs = _record(None, 64, file=SYSTEM_FILE, line=44, problem="an unknown width")
    found = compare_layouts(RecordSet((ours,), {"t": ours}), RecordSet((theirs,), {"t": theirs}), _is_project)
    assert [(finding.kind, finding.typedef) for finding in found] == [(LayoutFindingKind.UNREADABLE, "t")]


def test_nested_members_are_compared_by_path_and_scalar_extent():
    ours = _record("outer", 64, Member(("in",), 0, 64, scalar=False), Member(("in", "a"), 0, INT_BITS), Member(("in", "b"), 32, INT_BITS))
    moved = _record("outer", 64, Member(("in",), 0, 64, scalar=False), Member(("in", "a"), 32, INT_BITS), Member(("in", "b"), 0, INT_BITS))
    assert "member in.a" in str(layout_difference(ours, moved, strict_names=True))
    flattened = _record("outer", 64, Member(("a",), 0, INT_BITS), Member(("b",), 32, INT_BITS))
    assert layout_difference(ours, flattened, strict_names=False) is None
    assert "member names differ" in str(layout_difference(ours, flattened, strict_names=True))


def test_same_records_is_strict_multiset_equality():
    other = _record("frame", 64, _member("kind", 0, INT_BITS), _member("mark", 32, CHAR_BITS))
    assert same_records([PLAIN, other], [other, PLAIN]) is None
    assert same_records([PLAIN], [other]) is PLAIN
    assert same_records([PLAIN], [PLAIN, PLAIN]) is PLAIN
    assert same_records([PLAIN, PLAIN], [PLAIN]) is PLAIN
    assert same_records([], [other]) is other
    unreadable = _record("frame", 64, *PLAIN.members, problem="unknown")
    assert same_records([unreadable], [unreadable]) is unreadable
