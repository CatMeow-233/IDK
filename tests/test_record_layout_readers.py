from __future__ import annotations

import pytest
from record_layout_support import (
    cbmc_accepts,
    cbmc_unit_records,
    clang_accepts,
    clang_dump,
    clang_layout_dump,
    clang_unit_records,
    declarations_forging_a_list_entry,
    layout_assertions,
    named,
)

from leanc.backends.dwarf_records import NO_UNIT_ADDRESS_BYTES, DwarfDumpError, clang_records
from leanc.backends.layout_dump import LAYOUT_DUMP_FLAGS, laid_out_records
from leanc.rules.line_control import line_control_names
from leanc.rules.preprocessor import identifiers
from leanc.rules.record_census import BUILTIN_RECORD_TAGS, ListedRecord, census_differences
from leanc.rules.record_layout import RecordKind, RecordSet, compare_layouts

SAMPLE = """
struct plain { char c; int i; short s; long l; };
struct nested { struct plain p; char tail; };
union overlay { int i; char c[6]; double d; };
struct with_union { char lead; union overlay u; };
struct arrays { char a[3]; int grid[2][3]; struct plain items[2]; };
struct pointers { void *p; int (*f)(void); char **pp; };
struct bits { unsigned a : 3; unsigned b : 13; unsigned : 0; unsigned c : 1; int d; };
struct packed_one { char c; int i; } __attribute__((packed));
struct aligned_const { char c; } __attribute__((aligned(16)));
struct flex { int n; char data[]; };
struct anon_members { int head; struct { short x; short y; }; union { int i; float f; }; };
struct floats { float f; double d; _Bool b; };
enum color { RED, GREEN };
struct with_enum { enum color c; char after; };
typedef struct { int a; char b; } typedef_only_t;
struct uses {
    struct plain a; struct nested b; union overlay c; struct with_union d; struct arrays e; struct pointers f;
    struct bits g; struct packed_one h; struct aligned_const i; struct anon_members k; struct floats l;
    struct with_enum m; typedef_only_t n;
};
struct uses anchor;
struct flex *flex_anchor;
int main(void) { return (int)sizeof(anchor) + (int)sizeof(*flex_anchor); }
"""
SAMPLE_TAGS = (
    "plain", "nested", "overlay", "with_union", "arrays", "pointers", "bits", "packed_one", "aligned_const", "flex",
    "anon_members", "floats", "with_enum", "uses",
)
BIT_FIELD_MEMBERS = [(("a",), 0, 3, True), (("b",), 3, 13, True), (("c",), 32, 1, True), (("d",), 64, 32, False)]
STATIC_ASSERTION_FAILED_EXIT = 6
EMPTY_UNIT = "int only_a_prototype(int);\n"
TYPE_NAMES = (
    "typedef void w_fn(void);\ntypedef int w_open[];\ntypedef void w_void;\ntypedef struct w_forward w_forward_t;\n"
    "typedef int (*w_callback)(int);\ntypedef const unsigned long w_fixed;\ntypedef _Atomic int w_shared;\n"
    "typedef long double w_real;\ntypedef int w_none[0];\ntypedef double w_grid[2][3];\ntypedef __int128 w_wide;\n"
    "enum w_color { W_RED, W_GREEN };\ntypedef enum { W_ON, W_OFF } w_small;\ntypedef struct { int a; } w_record_t;\n"
    "typedef w_record_t w_rows[3];\ntypedef w_open *w_open_p;\nenum w_later;\n"
    "int main(void) { void local(void); { typedef int w_inner; enum w_block { W_X }; return (int)sizeof(w_inner); } }\n"
)
HOSTILE_NAMES = (
    'int hostile __asm__("a\\nb\\t\\"c\\\\\\\\  DW_AT_byte_size\\t(0x40)");\n'
    '#line 3 "odd \\"na\\\\me\\"\\n              DW_AT_declaration\\t(true).h"\n'
    "struct in_odd { int a; };\nstruct in_odd v;\n"
)
QUOTED_NAME = '#line 3 "odd \\"q\\" \\\\ name.h"\nstruct in_quoted { int a; };\nstruct in_quoted v;\n'
MODELLED_FORMAT = "elf64-x86-64"
MODELLED_ADDRESS_BYTES = 8
THIRTY_TWO_BIT = ("-m32",)
THIRTY_TWO_BIT_FORMAT = "elf32-i386"
THIRTY_TWO_BIT_ADDRESS_BYTES = 4
KEPT_RECORD = "struct w_frame { int a; };\nstruct w_frame w_keep;\n"
VA_LIST_TAG = "__va_list_tag"
UNIT_HEADER = f"unit.o:\tfile format {MODELLED_FORMAT}\n\n.debug_info contents:\n"
UNIT_LINE = (
    "0x00000000: Compile Unit: length = 0x00000020, format = DWARF32, version = 0x0005, unit_type = DW_UT_compile, "
    "abbr_offset = 0x0000, addr_size = 0x08 (next unit at 0x00000024)\n\n"
)
UNIT_ENTRY = '0x0000000c: DW_TAG_compile_unit\n              DW_AT_name\t("unit.c")\n              DW_AT_comp_dir\t("/work")\n'
RECORD_ENTRY = (
    "\n0x00000020:   DW_TAG_structure_type\n"
    '                DW_AT_name\t("frame")\n'
    "                DW_AT_byte_size\t(0x04)\n"
    '                DW_AT_decl_file\t("/work/unit.c")\n'
    "                DW_AT_decl_line\t(3)\n"
)
MINIMAL_DUMP = UNIT_HEADER + UNIT_LINE + UNIT_ENTRY + RECORD_ENTRY
ATOMIC_ENTRY = "\n0x00000030:   DW_TAG_atomic_type\n                DW_AT_type\t({target})\n"
ATOMIC_OF_NOTHING = "\n0x00000030:   DW_TAG_atomic_type\n"
ATOMIC_VECTOR = "typedef int w_vec __attribute__((vector_size(16)));\ntypedef _Atomic w_vec w_shared;\n"
PLACES = (
    "struct w_fwd;\nstruct w_fwd *w_p;\nstruct\nw_fwd { int z; };\n"
    "struct w_outer { struct { int a; } in; struct { long b; } *far; struct { char c; } items[2]; };\nstruct w_outer w_o;\n"
    "int main(void) { return w_p ? w_p->z + (int)w_o.far->b : (int)sizeof(w_o); }\n"
)
FORWARD_LINE = 1
KEYWORD_LINE = 3
TAG_LINE = 4
ATOMICS = (
    "struct w_three { unsigned char a[3]; };\ntypedef _Atomic struct w_three w_cell;\ntypedef _Atomic int w_count;\n"
    "typedef _Atomic(char *) w_text;\ntypedef _Atomic _Complex float w_wave;\ntypedef _Atomic union { int i; } w_either;\n"
    "enum w_e { W_A };\ntypedef _Atomic enum w_e w_kind;\ntypedef const _Atomic w_cell *w_far;\n"
)

def _tagged(records) -> list:
    return [named(records, tag) for tag in SAMPLE_TAGS]


def test_the_debug_info_reader_gives_the_sizes_and_offsets_clang_compiles(tmp_path, needs_dwarfdump):
    records = _tagged(clang_unit_records(tmp_path, SAMPLE).records)
    lines = [line for record in records for line in layout_assertions(record)]
    accepted = clang_accepts(tmp_path, SAMPLE + "\n".join(lines) + "\n")
    assert accepted.returncode == 0, accepted.stderr
    wrong = lines[0].replace("== ", "== 1 + ")
    assert clang_accepts(tmp_path, SAMPLE + wrong + "\n").returncode != 0


def test_the_symbol_table_reader_gives_the_sizes_and_offsets_cbmc_analyses(tmp_path, needs_cbmc):
    records = _tagged(cbmc_unit_records(tmp_path, SAMPLE).records)
    lines = [line for record in records for line in layout_assertions(record)]
    accepted = cbmc_accepts(tmp_path, SAMPLE + "\n".join(lines) + "\n")
    assert accepted.returncode == 0, accepted.stdout[-2000:]
    wrong = lines[0].replace("== ", "== 1 + ")
    assert cbmc_accepts(tmp_path, SAMPLE + wrong + "\n").returncode == STATIC_ASSERTION_FAILED_EXIT


def test_both_readers_describe_every_sample_record_the_same_way(tmp_path, needs_dwarfdump, needs_cbmc):
    clang = clang_unit_records(tmp_path, SAMPLE)
    cbmc = cbmc_unit_records(tmp_path, SAMPLE)
    assert len(clang.records) == len(cbmc.records) > len(SAMPLE_TAGS)
    assert compare_layouts(cbmc, RecordSet(clang.records, clang.typedefs), lambda record: True) == []
    assert set(clang.typedefs) == set(cbmc.typedefs) == {"typedef_only_t"}
    assert set(clang.tags) == {f"{record.kind.value} {record.tag}" for record in _tagged(clang.records)}


def test_file_scope_names_of_complete_object_types_are_listed_for_probing(tmp_path, needs_dwarfdump):
    records = clang_unit_records(tmp_path, TYPE_NAMES)
    assert set(records.objects) == {
        "w_callback", "w_fixed", "w_shared", "w_real", "w_none", "w_grid", "w_wide", "enum w_color", "w_small", "w_rows",
        "w_open_p",
    }
    assert set(records.typedefs) == {"w_record_t"}
    assert {file for file in records.objects.values()} == {str(tmp_path / "unit.c")}


def test_bit_fields_keep_their_bit_offsets_in_both_readers(tmp_path, needs_dwarfdump, needs_cbmc):
    for records in (clang_unit_records(tmp_path, SAMPLE).records, cbmc_unit_records(tmp_path, SAMPLE).records):
        members = named(records, "bits").members
        assert [(member.path, member.bit_offset, member.bit_size, member.bit_field) for member in members] == BIT_FIELD_MEMBERS


def test_a_unit_without_debug_info_is_an_empty_record_set(tmp_path, needs_dwarfdump):
    records = clang_unit_records(tmp_path, EMPTY_UNIT)
    assert not records.has_unit and records.records == () and not records.typedefs and not records.tags
    assert (records.object_format, records.address_bytes) == (MODELLED_FORMAT, NO_UNIT_ADDRESS_BYTES)
    other = clang_unit_records(tmp_path, EMPTY_UNIT, THIRTY_TWO_BIT)
    assert not other.has_unit and (other.object_format, other.address_bytes) == (THIRTY_TWO_BIT_FORMAT, NO_UNIT_ADDRESS_BYTES)


def test_the_object_format_and_the_address_size_are_those_of_the_target_clang_compiled_for(tmp_path, needs_dwarfdump):
    native = clang_unit_records(tmp_path, KEPT_RECORD)
    other = clang_unit_records(tmp_path, KEPT_RECORD, THIRTY_TWO_BIT)
    assert (native.object_format, native.address_bytes) == (MODELLED_FORMAT, MODELLED_ADDRESS_BYTES)
    assert (other.object_format, other.address_bytes) == (THIRTY_TWO_BIT_FORMAT, THIRTY_TWO_BIT_ADDRESS_BYTES)


def test_an_attribute_string_with_line_breaks_adds_an_entry_to_the_record_list(tmp_path, needs_dwarfdump):
    forging = declarations_forging_a_list_entry(VA_LIST_TAG)
    plain = laid_out_records(clang_layout_dump(tmp_path, KEPT_RECORD, THIRTY_TWO_BIT))
    forged = laid_out_records(clang_layout_dump(tmp_path, forging, THIRTY_TWO_BIT))
    assert VA_LIST_TAG not in {record.tag for record in plain}
    assert VA_LIST_TAG in {record.tag for record in forged}
    assert VA_LIST_TAG not in identifiers(clang_accepts(tmp_path, forging, ("-E",)).stdout)


def test_a_file_name_with_a_line_break_forges_the_dump_and_is_refused_by_the_line_control_check(tmp_path, needs_dwarfdump):
    dump = clang_dump(tmp_path, HOSTILE_NAMES)
    assert '("a\\nb\\t\\"c\\\\\\\\  DW_AT_byte_size\\t(0x40)")' in dump
    assert "\n              DW_AT_declaration\t(true).h" in dump
    assert [record.tag for record in clang_records(dump).records] == []
    assert [record.tag for record in clang_records(clang_dump(tmp_path, HOSTILE_NAMES.replace("\\n", " "))).records] == ["in_odd"]
    accepted = clang_accepts(tmp_path, HOSTILE_NAMES, ("-E",))
    assert accepted.returncode == 0
    assert line_control_names(accepted.stdout).unreadable_lines


def test_a_file_name_with_quotes_and_a_backslash_is_read_as_printed(tmp_path, needs_dwarfdump):
    records = clang_unit_records(tmp_path, QUOTED_NAME)
    assert named(records.records, "in_quoted").file == str(tmp_path / 'odd "q" \\ name.h')
    preprocessed = clang_accepts(tmp_path, QUOTED_NAME, ("-E",)).stdout
    controls = line_control_names(preprocessed)
    assert controls.unreadable_lines == () and 'odd "q" \\ name.h' in controls.names


def test_the_minimal_dump_is_read():
    records = clang_records(MINIMAL_DUMP)
    assert (records.comp_dir, records.unit_name) == ("/work", "unit.c")
    assert (records.object_format, records.address_bytes) == (MODELLED_FORMAT, MODELLED_ADDRESS_BYTES)
    assert [(record.label, record.size_bits, record.file, record.line) for record in records.records] == [
        ("struct frame", 32, "/work/unit.c", 3)
    ]


@pytest.mark.parametrize(
    "dump, words",
    [
        ("", "0 file header"),
        (UNIT_HEADER + UNIT_HEADER + UNIT_LINE + UNIT_ENTRY, "2 file header"),
        (UNIT_HEADER + UNIT_LINE + UNIT_ENTRY + UNIT_LINE + UNIT_ENTRY.replace("0x0000000c", "0x00000030"), "2 unit header"),
        (UNIT_HEADER + UNIT_LINE, "not one compile unit"),
        (UNIT_HEADER + UNIT_ENTRY, "0 unit header"),
        (MINIMAL_DUMP.replace("0x00000020", "0x0000000c"), "goes back to offset"),
        (MINIMAL_DUMP + '                DW_AT_name\t("again")\n', "repeats DW_AT_name"),
        (MINIMAL_DUMP + "warning: something odd\n", "unknown shape"),
        (MINIMAL_DUMP.replace("0x00000020:   DW_TAG", "0x00000020:    DW_TAG"), "unknown indentation"),
        (MINIMAL_DUMP.replace("0x00000020:   DW_TAG", "0x00000020:       DW_TAG"), "skips a nesting level"),
        (UNIT_HEADER + UNIT_LINE + RECORD_ENTRY, "starts below the top level"),
        (UNIT_HEADER + UNIT_LINE + '              DW_AT_name\t("unit.c")\n', "attribute outside an entry"),
        (MINIMAL_DUMP.replace("              DW_AT_comp_dir\t(\"/work\")\n", ""), "no readable DW_AT_comp_dir"),
    ],
)
def test_a_dump_of_another_shape_is_refused(dump, words):
    with pytest.raises(DwarfDumpError, match=words):
        clang_records(dump)


@pytest.mark.parametrize(
    "entry, problem",
    [
        (RECORD_ENTRY.replace("(0x04)", "(DW_OP_something)"), "not a number"),
        (RECORD_ENTRY.replace('("/work/unit.c")', "(1)"), "not a quoted file name"),
        (RECORD_ENTRY.replace('("frame")', "(frame)"), "not a quoted string"),
    ],
)
def test_a_record_with_an_unreadable_attribute_is_kept_as_unreadable(entry, problem):
    (record,) = clang_records(UNIT_HEADER + UNIT_LINE + UNIT_ENTRY + entry).records
    assert problem in str(record.problem)


@pytest.mark.parametrize(
    "line, names, unreadable",
    [
        ('# 3 "include/w.h"', {"include/w.h"}, ()),
        ('# 3 "include/w.h" 1 3 4', {"include/w.h"}, ()),
        ('  #line 7 "a \\"b\\" \\\\ c.h"', {'a "b" \\ c.h'}, ()),
        ("#line 9", set(), ()),
        ("#pragma pack(1)", set(), ()),
        ("int x = 3;", set(), ()),
        ('# 3 "a\\nb.h"', set(), (1,)),
        ('# 3 "a\\012b.h"', set(), (1,)),
        ('# 3 "a\tb.h"', set(), (1,)),
        ('# 3 "a.h" trailing', set(), (1,)),
        ('# 3 "a.h"\r', set(), (1,)),
        ('#\f3 "a\\x41.h"', set(), (1,)),
        ('# 3 L"a.h"', set(), (1,)),
        ('# 3 "unterminated', set(), (1,)),
    ],
)
def test_line_controls_name_files_only_in_the_plain_spelling(line, names, unreadable):
    controls = line_control_names(line)
    assert (set(controls.names), controls.unreadable_lines) == (names, unreadable)


def test_cbmc_places_a_tagged_record_at_the_keyword_of_its_definition_and_clang_at_its_tag(tmp_path, needs_dwarfdump, needs_cbmc):
    ours = named(cbmc_unit_records(tmp_path, PLACES).records, "w_fwd")
    theirs = named(clang_unit_records(tmp_path, PLACES).records, "w_fwd")
    assert (ours.line, ours.place[1], theirs.place[1]) == (FORWARD_LINE, KEYWORD_LINE, TAG_LINE)
    assert ours.place[0] == theirs.place[0] == str(tmp_path / "unit.c")


def test_records_held_by_value_are_marked_as_embedded(tmp_path, needs_dwarfdump):
    records = clang_unit_records(tmp_path, PLACES).records
    embedded = {tuple(sorted(record.direct_names())): record.embedded for record in records if record.tag is None}
    assert embedded == {("a",): True, ("b",): False, ("c",): False}
    assert not any(record.embedded for record in records if record.tag is not None)


def test_atomic_types_over_records_and_complex_numbers_are_listed(tmp_path, needs_dwarfdump):
    assert clang_unit_records(tmp_path, ATOMICS).padded_atomics == ("struct w_three", "the type complex", "unnamed union")
    assert clang_unit_records(tmp_path, SAMPLE).padded_atomics == ()


def test_an_atomic_type_is_followed_to_what_it_wraps():
    assert clang_records(MINIMAL_DUMP + ATOMIC_ENTRY.format(target='0x00000020 "frame"')).padded_atomics == ("struct frame",)


@pytest.mark.parametrize("target, reason", [("0x00000030", "a type chain that is too long"), ("0x00000044", "a type reference that names no entry")])
def test_an_atomic_type_that_leads_nowhere_is_unreadable(target, reason):
    with pytest.raises(DwarfDumpError, match="DW_TAG_atomic_type cannot be read") as unreadable:
        clang_records(MINIMAL_DUMP + ATOMIC_ENTRY.format(target=target))
    assert reason in str(unreadable.value)


def test_an_atomic_type_of_nothing_or_of_a_vector_is_listed(tmp_path, needs_dwarfdump):
    assert clang_records(MINIMAL_DUMP + ATOMIC_OF_NOTHING).padded_atomics == ("void",)
    assert clang_unit_records(tmp_path, ATOMIC_VECTOR).padded_atomics == ("the type DW_TAG_array_type",)


LISTED = (
    "typedef struct { int a; } w_a, w_b;\nstruct w_t { int z; };\ntypedef const struct { int c; } w_c;\n"
    "static const struct { int q; } w_tab[1];\nunion w_u { int i; char c; };\n"
    "int w_f(const w_a *a, const w_b *b, const w_c *c, const struct w_t *t, const union w_u *u)\n"
    "{ typedef struct { int v; } w_local; w_local v = {1}; return v.v + w_tab[0].q + a->a + b->a + c->c + t->z + u->i; }\n"
)
LISTED_RECORDS = {
    ListedRecord(RecordKind.STRUCT, None, 1, frozenset({"w_a", "w_b"})),
    ListedRecord(RecordKind.STRUCT, "w_t", 2),
    ListedRecord(RecordKind.STRUCT, None, 3),
    ListedRecord(RecordKind.STRUCT, None, 4),
    ListedRecord(RecordKind.UNION, "w_u", 5),
    ListedRecord(RecordKind.STRUCT, None, 7, frozenset({"w_local"})),
}
EXPRESSION_ONLY = "unsigned w_f(void) { return (unsigned)sizeof(struct w_in { int a; char b; }) + (unsigned)sizeof(struct { long q; }); }\n"
NEVER_MEASURED = (
    "void w_g(struct { char c; } *p);\nvoid *w_q = (struct { long q; } *)0;\nextern __typeof__(struct { int t; } *) w_e;\n"
    "static int w_un(void) { struct w_loc { int a; char b; } v = {1, 2}; return v.a + v.b; }\n"
)
VARIADIC = (
    "#include <stdarg.h>\nint w_sum(int n, ...) { va_list ap; int t = 0; va_start(ap, n); "
    "while (n-- > 0) t += va_arg(ap, int); va_end(ap); return t; }\n"
)


def _declared(records) -> list:
    return [record for record in records if record.tag not in BUILTIN_RECORD_TAGS]


def test_each_record_is_listed_with_its_line_and_the_typedef_names_that_name_it_directly(tmp_path, needs_dwarfdump):
    assert set(clang_unit_records(tmp_path, LISTED).listed) == LISTED_RECORDS


@pytest.mark.parametrize("text", [SAMPLE, LISTED, PLACES, VARIADIC])
def test_clang_lists_each_record_it_lays_out_when_none_is_declared_inside_an_expression(tmp_path, needs_dwarfdump, text):
    laid_out = laid_out_records(clang_layout_dump(tmp_path, text))
    listed = clang_unit_records(tmp_path, text).listed
    assert len(_declared(laid_out)) == len(_declared(listed))
    assert census_differences(laid_out, listed) == []


def test_clang_lays_out_and_does_not_list_a_record_declared_inside_an_expression(tmp_path, needs_dwarfdump):
    laid_out = laid_out_records(clang_layout_dump(tmp_path, EXPRESSION_ONLY))
    assert [(record.tag, record.line) for record in _declared(laid_out)] == [("w_in", None), (None, 1)]
    assert clang_unit_records(tmp_path, EXPRESSION_ONLY).listed == ()
    assert len(census_differences(laid_out, ())) == len(_declared(laid_out))


def test_the_layout_dump_holds_records_clang_completes_and_never_needs_a_layout_for(tmp_path, needs_dwarfdump):
    laid_out = laid_out_records(clang_layout_dump(tmp_path, NEVER_MEASURED))
    assert [(record.tag, record.line) for record in _declared(laid_out)] == [(None, 1), (None, 2), (None, 3), ("w_loc", None)]
    assert clang_unit_records(tmp_path, NEVER_MEASURED).listed == ()
    assert {record.tag for record in laid_out if record.tag in BUILTIN_RECORD_TAGS} == BUILTIN_RECORD_TAGS


TRAILING_PACKED = "struct w_wire { char kind; int length; } __attribute__((packed));\nstruct w_wire w_v;\n"
WIRE = "struct w_wire"
PACKED_BITS = 40
UNPACKED_BITS = 64


def test_the_listing_options_lay_a_record_out_before_an_attribute_after_its_brace_applies(tmp_path, needs_dwarfdump):
    measured = clang_unit_records(tmp_path, TRAILING_PACKED).tags[WIRE].size_bits
    listing = clang_unit_records(tmp_path, TRAILING_PACKED, LAYOUT_DUMP_FLAGS).tags[WIRE].size_bits
    assert (measured, listing) == (PACKED_BITS, UNPACKED_BITS)
