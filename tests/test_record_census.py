from __future__ import annotations

import pytest

from leanc.backends.layout_dump import LayoutDumpError, laid_out_records
from leanc.rules.record_census import BUILTIN_RECORD_TAGS, LaidOutRecord, ListedRecord, census_differences
from leanc.rules.record_layout import RecordKind

STRUCT = RecordKind.STRUCT
UNION = RecordKind.UNION
AST_HEADER = "*** Dumping AST Record Layout"
IRGEN_HEADER = "*** Dumping IRgen Record Layout"
LAYOUT = "Layout: <ASTRecordLayout\n  Size:64\n  DataSize:64\n  Alignment:32\n  FieldOffsets: [0, 32]>\n"
ENTRY = "\n" + AST_HEADER + "\nType: {label}\n\n" + LAYOUT
IRGEN_ENTRY = (
    "\n" + IRGEN_HEADER + "\nRecord: RecordDecl 0x55d0 <a.c:7:9, col:32> col:9 struct definition\n"
    "|-FieldDecl 0x55d1 <col:18, col:22> col:22 referenced x 'int'\n\nLayout: <CGRecordLayout\n"
    "  LLVMType:%struct.w_point = type { i32, i32 }\n  IsZeroInitializable:1\n  BitFields:[\n]>\n"
)
TAGGED = LaidOutRecord("struct s", STRUCT, "s")
PLACED = LaidOutRecord("struct (unnamed at a.c:5:9)", STRUCT, None, 5)
TYPEDEF_NAMED = LaidOutRecord("w_point")
UNLISTED = "which its debug information does not list"
NOT_LAID_OUT = "that clang's layout dump does not hold"
NO_DECLARATION_LINE = "without a declaration line"
LABELS = {
    "struct s": TAGGED,
    "union w_u": LaidOutRecord("union w_u", UNION, "w_u"),
    "struct (unnamed at a.c:5:9)": PLACED,
    "union (unnamed at /usr/include/x (1)/a b.h:18:27)": LaidOutRecord("union (unnamed at /usr/include/x (1)/a b.h:18:27)", UNION, None, 18),
    "struct w_outer::(unnamed at a.c:9:18)": LaidOutRecord("struct w_outer::(unnamed at a.c:9:18)", STRUCT, None, 9),
    "union w_outer::(anonymous at a.c:9:40)": LaidOutRecord("union w_outer::(anonymous at a.c:9:40)", UNION, None, 9),
    "struct (unnamed struct at a.c:3:1)::(unnamed at a.c:4:2)": LaidOutRecord(
        "struct (unnamed struct at a.c:3:1)::(unnamed at a.c:4:2)", STRUCT, None, 4
    ),
    "w_point": TYPEDEF_NAMED,
    "max_align_t": LaidOutRecord("max_align_t"),
}
IRGEN_END = "]>\n"
BIT_FIELD_ENTRY = IRGEN_ENTRY[: -len(IRGEN_END)] + "    <CGBitFieldInfo Offset:0 Size:3 IsSigned:1 StorageSize:8 StorageOffset:0>\n" + IRGEN_END
OPEN_ENTRY = "\n" + AST_HEADER + "\nType: struct s\n\nLayout: <ASTRecordLayout\n"
UNKNOWN_SHAPE = "has an unknown shape"
NO_RECORD_NAME = "does not name the record of its entry"
ENDS_INSIDE_AN_ENTRY = "ends inside an entry"
UNKNOWN_NAME = "names a record in an unknown way"
ENTRY_INSIDE_ANOTHER = "starts an entry inside another"
LAST_LAYOUT_LINE_END = ">\n"
OFFSETS_END = "2]>\n"
UNREADABLE_DUMPS = {
    "text before the first entry": ("warning: something\n" + ENTRY.format(label="struct s"), UNKNOWN_SHAPE),
    "text after an entry": (ENTRY.format(label="struct s") + "  Size:64\n", UNKNOWN_SHAPE),
    "entry without a record name": ("\n" + AST_HEADER + "\n\n" + LAYOUT, NO_RECORD_NAME),
    "entry cut after its header": (ENTRY.format(label="struct s") + "\n" + AST_HEADER, ENDS_INSIDE_AN_ENTRY),
    "entry cut after its record name": (ENTRY.format(label="struct s") + "\n" + AST_HEADER + "\nType: struct t\n", ENDS_INSIDE_AN_ENTRY),
    "entry cut inside its layout lines": (
        ENTRY.format(label="struct s") + OPEN_ENTRY + "  Size:64\n  DataSize:64\n  Alignment:32\n",
        ENDS_INSIDE_AN_ENTRY,
    ),
    "entry cut before the end of its last layout line": (ENTRY.format(label="struct s")[: -len(LAST_LAYOUT_LINE_END)], UNKNOWN_SHAPE),
    "entry cut inside the offsets of its last layout line": (ENTRY.format(label="struct s")[: -len(OFFSETS_END)], UNKNOWN_SHAPE),
    "code generation entry cut before its end": (ENTRY.format(label="struct s") + IRGEN_ENTRY[: -len(IRGEN_END)], ENDS_INSIDE_AN_ENTRY),
    "code generation entry cut before its end and followed by a whole entry": (
        ENTRY.format(label="struct s") + IRGEN_ENTRY[: -len(IRGEN_END)] + ENTRY.format(label="struct t"),
        ENTRY_INSIDE_ANOTHER,
    ),
    "label of another shape": (ENTRY.format(label="struct s t"), UNKNOWN_NAME),
    "class label": (ENTRY.format(label="class s"), UNKNOWN_NAME),
    "layout line of another shape": (OPEN_ENTRY + "  VBaseOffsets: []>\n", UNKNOWN_SHAPE),
    "header inside an entry": ("\n" + AST_HEADER + "\n" + AST_HEADER + "\nType: struct s\n", NO_RECORD_NAME),
    "header inside the layout lines of an entry": (OPEN_ENTRY + ENTRY.format(label="struct forged"), UNKNOWN_SHAPE),
    "header inside a code generation entry": (
        IRGEN_ENTRY[: -len(IRGEN_END)] + ENTRY.format(label="struct forged") + IRGEN_END,
        ENTRY_INSIDE_ANOTHER,
    ),
}


def _listed(tag: str | None = None, line: int | None = 5, names: tuple[str, ...] = (), kind: RecordKind = STRUCT) -> ListedRecord:
    return ListedRecord(kind, tag, line, frozenset(names))


LISTED_TAG = LaidOutRecord("struct u", STRUCT, "u")
ON_A_LISTED_LINE = LaidOutRecord("struct (unnamed at a.c:7:9)", STRUCT, None, 7)
ON_A_LINE_LISTED_WITH_A_TYPEDEF = LaidOutRecord("struct (unnamed at a.c:8:9)", STRUCT, None, 8)
WHOLE_LIST = (LISTED_TAG, ON_A_LISTED_LINE, ON_A_LINE_LISTED_WITH_A_TYPEDEF)
WHOLE_DEBUG_INFORMATION = (_listed("u", 9), _listed(None, 7), _listed(None, 8, ("w_named",)))
RECORDS_THE_DEBUG_INFORMATION_LACKS = {"tagged": TAGGED, "unnamed": PLACED, "named by a typedef": TYPEDEF_NAMED}
ADDED_ENTRIES = {
    "record clang declares itself": LaidOutRecord("struct __va_list_tag", STRUCT, "__va_list_tag"),
    "record of the tag that is not listed": TAGGED,
    "record of a listed tag": LISTED_TAG,
    "unnamed record on the line that is not listed": PLACED,
    "unnamed record on a listed line": ON_A_LISTED_LINE,
    "record under a listed typedef name": LaidOutRecord("w_named"),
    "record under a name nothing lists": LaidOutRecord("w_other"),
}


@pytest.mark.parametrize("label", LABELS)
def test_each_way_clang_names_a_laid_out_record_is_read(label):
    assert laid_out_records(ENTRY.format(label=label)) == (LABELS[label],)


def test_entries_are_read_in_order_and_code_generation_entries_are_skipped():
    dump = ENTRY.format(label="struct s") + IRGEN_ENTRY + ENTRY.format(label="w_point") + IRGEN_ENTRY
    assert laid_out_records(dump) == (TAGGED, TYPEDEF_NAMED)


def test_a_compile_that_lays_out_nothing_gives_no_records():
    assert laid_out_records("") == ()
    assert laid_out_records("\n\n") == ()


def test_the_bit_field_lines_of_a_code_generation_entry_are_skipped():
    assert laid_out_records(ENTRY.format(label="struct s") + BIT_FIELD_ENTRY + ENTRY.format(label="w_point")) == (TAGGED, TYPEDEF_NAMED)


@pytest.mark.parametrize("name", UNREADABLE_DUMPS)
def test_a_layout_dump_of_another_shape_is_refused_for_its_own_reason(name):
    dump, reason = UNREADABLE_DUMPS[name]
    with pytest.raises(LayoutDumpError) as refusal:
        laid_out_records(dump)
    assert reason in str(refusal.value)


@pytest.mark.parametrize("lacking", RECORDS_THE_DEBUG_INFORMATION_LACKS)
@pytest.mark.parametrize("added", ADDED_ENTRIES)
@pytest.mark.parametrize("copies", [1, 2])
def test_entries_added_to_the_list_do_not_hide_a_record_the_debug_information_lacks(lacking, added, copies):
    assert census_differences(WHOLE_LIST, WHOLE_DEBUG_INFORMATION) == []
    additions = [ADDED_ENTRIES[added]] * copies
    held = [*WHOLE_LIST, RECORDS_THE_DEBUG_INFORMATION_LACKS[lacking]]
    assert census_differences([*held, *additions], WHOLE_DEBUG_INFORMATION)
    assert census_differences([*additions, *held], WHOLE_DEBUG_INFORMATION)


def test_lists_that_hold_the_same_records_agree():
    laid_out = [TAGGED, PLACED, TYPEDEF_NAMED, LaidOutRecord("union w_u", UNION, "w_u")]
    listed = [_listed("s", 2), _listed(None, 5), _listed(None, 7, ("w_point", "w_other")), _listed("w_u", 9, kind=UNION)]
    assert census_differences(laid_out, listed) == []
    assert census_differences([], []) == []


def test_a_tagged_record_clang_laid_out_twice_and_lists_once_is_a_difference():
    assert census_differences([TAGGED, TAGGED], [_listed("s")]) == [
        "clang laid out 2 record(s) named struct s and its debug information lists 1"
    ]


def test_a_tag_counts_per_kind():
    differences = census_differences([TAGGED], [_listed("s", kind=UNION)])
    assert differences == [
        "clang laid out 1 record(s) named struct s and its debug information lists 0",
        "clang laid out 0 record(s) named union s and its debug information lists 1",
    ]


def test_an_unnamed_record_needs_a_listed_record_of_its_kind_on_its_line():
    assert census_differences([PLACED], [_listed(None, 5)]) == []
    for other in (_listed(None, 6), _listed(None, 5, kind=UNION)):
        differences = census_differences([PLACED], [other])
        assert len(differences) == 2 and UNLISTED in differences[0] and NOT_LAID_OUT in differences[1]


def test_two_unnamed_records_on_one_line_need_two_listed_records():
    assert census_differences([PLACED, PLACED], [_listed(None, 5), _listed(None, 5)]) == []
    assert census_differences([PLACED, PLACED], [_listed(None, 5)]) == [f"clang laid out {PLACED.label}, {UNLISTED}"]


def test_a_record_a_typedef_names_does_not_stand_in_for_an_unnamed_record_on_its_line():
    differences = census_differences([TYPEDEF_NAMED, PLACED], [_listed(None, 5, ("w_point",))])
    assert differences == [f"clang laid out {PLACED.label}, {UNLISTED}"]
    assert census_differences([PLACED, TYPEDEF_NAMED], [_listed(None, 5, ("w_point",)), _listed(None, 5)]) == []


def test_a_record_clang_names_by_typedef_is_matched_by_that_name():
    assert census_differences([TYPEDEF_NAMED], [_listed(None, 3, ("w_other", "w_point"))]) == []
    differences = census_differences([TYPEDEF_NAMED], [_listed(None, 3, ("w_other",))])
    assert len(differences) == 2 and "clang laid out w_point" in differences[0] and NOT_LAID_OUT in differences[1]


def test_a_typedef_the_debug_information_drops_leaves_its_record_to_be_matched():
    assert census_differences([TYPEDEF_NAMED], [_listed(None, 3)]) == []


def test_a_listed_record_clang_did_not_lay_out_is_a_difference():
    assert census_differences([], [_listed(None, 7)]) == [f"the debug information lists an unnamed struct at line 7 {NOT_LAID_OUT}"]
    assert census_differences([], [_listed("s")]) == ["clang laid out 0 record(s) named struct s and its debug information lists 1"]


def test_a_record_without_a_declaration_line_is_a_difference_even_when_clang_laid_one_out_under_its_name():
    made_up = LaidOutRecord("struct __block_descriptor", STRUCT, "__block_descriptor")
    differences = census_differences([made_up], [_listed("__block_descriptor", None)])
    assert differences == [f"the debug information lists struct __block_descriptor {NO_DECLARATION_LINE}"]
    assert census_differences([], [_listed(None, None)])[0] == f"the debug information lists unnamed struct {NO_DECLARATION_LINE}"
    assert census_differences([TYPEDEF_NAMED], [_listed(None, None)])[1] == f"clang laid out w_point, {UNLISTED}"


@pytest.mark.parametrize("tag", sorted(BUILTIN_RECORD_TAGS))
def test_a_record_clang_declares_itself_needs_no_declaration_line_and_no_debug_entry(tag):
    builtin = LaidOutRecord(f"struct {tag}", STRUCT, tag)
    assert census_differences([builtin], [_listed(tag, None)]) == []
    assert census_differences([builtin], []) == []
    assert census_differences([], [_listed(tag, None)]) == []
