from __future__ import annotations

import dataclasses
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc import gate as gate_module
from leanc.backends.cbmc import program_inputs as program_inputs_module
from leanc.backends.cbmc import record_layouts as record_layouts_module
from leanc.backends.cbmc.constant_agreement import CONSTANT_RULE_ID
from leanc.backends.cbmc.evaluation_order import OpenOrder
from leanc.backends.cbmc.operand_conversions import OPERAND_RULE_ID, ReadUnit
from leanc.backends.cbmc.front_end_words import FrontEndWords
from leanc.backends.cbmc.gate import (
    APPROVED_MEANING,
    CONSTANT_AGREEMENT,
    OPERAND_AGREEMENT,
    LAYOUT_AGREEMENT,
    NO_PASS_WITHOUT_LAYOUT_AGREEMENT,
    RECORD_LAYOUT_PROBLEM,
    SHARED_MEANING,
    UNAPPLIED_FLAGS,
)
from leanc.backends.cbmc.record_layouts import (
    DEBUG_INFO_FLAGS,
    RECORD_CENSUS_RULE_ID,
    RECORD_LAYOUT_RULE_ID,
    RecordLayouts,
)
from leanc.backends.cbmc.symbol_records import cbmc_records
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.backends.cbmc.text_agreement import Agreement
from leanc.backends.dwarf_records import (
    DEBUG_INFO_ARGS,
    ClangRecords,
    DwarfDumpError,
    clang_records,
)
from leanc.backends.layout_dump import LAYOUT_DUMP_FLAGS
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.record_layout import BITS_PER_BYTE, Record, RecordSet
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.dwarfdump import DWARFDUMP_NAME
from leanc.toolchain.environment import toolchain

CLANG_STANDARD = "-std=c17"
CBMC_STANDARD = "--c11"
UNIT = "unit.c"
OBJECT = "unit.o"
PROGRAM = "unit"
TOOL_TIMEOUT_S = 120
GATE_TIMEOUT_S = 300
HEADER_FILE = "include/w.h"
SOURCE_FILE = "src/w.c"
HARNESS_FILE = "harness/w_harness.c"
SIGNATURE = "unsigned w_tally(const unsigned char *table, size_t count)"
PLAIN_HEADER = "#ifndef W_H\n#define W_H\n#include <stddef.h>\nunsigned w_tally(const unsigned char *table, size_t count);\n#endif\n"
HARNESS = (
    '#include <assert.h>\n#include <stddef.h>\n#include "leanc.h"\n#include "w.h"\n'
    "int main(void)\n{\n    unsigned char table[4];\n    size_t count = nondet_size_t();\n    LEANC_ASSUME(count <= 4);\n"
    "    for (size_t i = 0; i < 4; i++) {\n        table[i] = nondet_uchar();\n    }\n"
    '    unsigned total = w_tally(table, count);\n    LEANC_REACH("called");\n    assert(total <= 4u * 255u);\n    return 0;\n}\n'
)
TALLY_BODY = (
    "unsigned w_tally(const unsigned char *table, size_t count)\n{\n    unsigned char window[4] = {0, 0, 0, 0};\n"
    "    unsigned total = 0;\n    if (count > 4) {\n        return 0;\n    }\n"
    "    for (size_t i = 0; i < count; i++) {\n        window[i] = table[i];\n    }\n"
    "    if (count == 4 && table[0] == 0xA7) {\n        window[@INDEX@] = 0;\n    }\n"
    "    for (size_t i = 0; i < count; i++) {\n        total += window[i];\n    }\n    return total;\n}\n"
)
INDEX_PLACEHOLDER = "@INDEX@"
SAFE_INDEX = "0"
WINDOW_LENGTH = 4
HEADER_WITHOUT_A_SIZE_TYPEDEF = (
    "#ifndef W_H\n#define W_H\n#define size_t __SIZE_TYPE__\nunsigned w_tally(const unsigned char *table, size_t count);\n#endif\n"
)
LIST_ENTRY_FORGED_BY_AN_ATTRIBUTE_STRING = (
    'struct w_forging {{ int a __attribute__((annotate("x\\n]>\\n\\n*** Dumping AST Record Layout\\nType: struct {tag}\\n\\n'
    "Layout: <ASTRecordLayout\\n  Size:192\\n  DataSize:192\\n  Alignment:64\\n  FieldOffsets: [0, 32, 64, 128]>\\n\\n"
    '*** Dumping IRgen Record Layout\\nRecord: x"))); }};\nstruct w_forging w_forged;\n'
)
UNION_TAIL = "struct w_frame { unsigned short kind; union { char name[14]; unsigned int speed; } body; };"
DISAGREEMENT = f"clang and CBMC do not agree on the record layouts of the editable source {SOURCE_FILE}"
NO_COMPARISON = "no layout comparison is possible"
NO_VERDICT = "no verdict is possible"
RULES_HELD_BESIDE_A_LAYOUT = {OPERAND_AGREEMENT: OPERAND_RULE_ID, CONSTANT_AGREEMENT: CONSTANT_RULE_ID, UNAPPLIED_FLAGS: "unapplied-flag"}
SECOND_ELEMENT = "static unsigned char w_bytes[16]; static unsigned char *w_second = (unsigned char *)(({record} *)w_bytes + 1);\n"
ELEMENT_DISTANCE = "(size_t)(w_second - w_bytes)"
STEP_OF_AN_OBJECT = "(size_t)((char *)(&{name} + 1) - (char *)&{name})"
EXECUTABLE = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
INDEX_PRINTER = '\n#include <stdio.h>\nint main(void) {{ printf("%zu", (size_t)({index})); return 0; }}\n'
EVERY_OBJECT = "*"
PROBED_OBJECT = "*/layouts/probed/*"
DUMP_REWRITER = (
    '#!/bin/sh\nfor a in "$@"; do last="$a"; done\ncase "$last" in\n'
    '{only}) "{real}" "$@" | sed {expression};;\n*) exec "{real}" "$@";;\nesac\n'
)
LISTING_REWRITER = (
    '#!/bin/sh\nfor a in "$@"; do [ "$a" = "{marker}" ] && {{ "{real}" "$@" | {rewriter}; exit 0; }}; done\nexec "{real}" "$@"\n'
)
STALLED_TOOL = "#!/bin/sh\nexec sleep {seconds}\n"
COMPILER_WRITING_NO_DEBUG_OBJECT = '#!/bin/sh\nfor a in "$@"; do [ "$a" = "{marker}" ] && exit 0; done\nexec "{real}" "$@"\n'


def declarations_forging_a_list_entry(tag: str) -> str:
    middle = len(tag) // 2
    return LIST_ENTRY_FORGED_BY_AN_ATTRIBUTE_STRING.format(tag=f'{tag[:middle]}" "{tag[middle:]}')


def second_element_of(record: str) -> str:
    return SECOND_ELEMENT.format(record=record)


def step_of(name: str) -> str:
    return STEP_OF_AN_OBJECT.format(name=name)


def tally_source(declarations: str, index: str = SAFE_INDEX) -> str:
    return f'#include "w.h"\n{declarations}\n{TALLY_BODY.replace(INDEX_PLACEHOLDER, index)}'


def layout_spec(
    *,
    flags: tuple[str, ...] = (),
    standard: str = "c17",
    more_sources: tuple[str, ...] = (),
    timeout_s: int = GATE_TIMEOUT_S,
    gates: tuple[str, ...] = ("compile", "cbmc"),
    signature: str = SIGNATURE,
) -> Spec:
    result, function = signature.partition("(")[0].rsplit(maxsplit=1)
    data = {
        "spec_id": "record-layout-unit",
        "version": 1,
        "title": "record layout unit test",
        "requirement": "test",
        "language": {"name": "c", "standard": standard},
        "target": {"function": function, "signature": signature, "returns": {"type": result}},
        "sources": {"editable": [SOURCE_FILE, *more_sources], "headers": [HEADER_FILE], "include_dirs": ["include"]},
        "compile": {"defines": [], "flags": list(flags)},
        "verification": {"harness": HARNESS_FILE, "checks": ["unsigned-overflow"], "unwind": 6, "timeout_s": timeout_s},
        "gates": list(gates),
    }
    return Spec.model_validate(data)


def layout_project(
    tmp_path: Path,
    *,
    source: str,
    header: str = PLAIN_HEADER,
    harness: str = HARNESS,
    flags: tuple[str, ...] = (),
    standard: str = "c17",
    more_sources: tuple[tuple[str, str], ...] = (),
    timeout_s: int = GATE_TIMEOUT_S,
    signature: str = SIGNATURE,
) -> BackendContext:
    root = tmp_path / "proj"
    for name, text in ((HEADER_FILE, header), (SOURCE_FILE, source), (HARNESS_FILE, harness), *more_sources):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    names = tuple(name for name, _ in more_sources)
    spec = layout_spec(flags=flags, standard=standard, more_sources=names, timeout_s=timeout_s, signature=signature)
    return make_context(spec, root, tmp_path / "run")


def _run(argv: list[str], directory: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=directory, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)


def _clang_dump(directory: Path, text: str, flags: tuple[str, ...]) -> str | None:
    tools = toolchain()
    (directory / UNIT).write_text(text)
    (directory / OBJECT).unlink(missing_ok=True)
    compiled = _run([str(tools.clang), CLANG_STANDARD, *flags, *DEBUG_INFO_FLAGS, "-c", UNIT, "-o", OBJECT], directory)
    if compiled.returncode != 0 or not (directory / OBJECT).is_file():
        return None
    dumped = _run([str(tools.dwarfdump), *DEBUG_INFO_ARGS, OBJECT], directory)
    return dumped.stdout if dumped.returncode == 0 else None


def clang_dump(directory: Path, text: str, flags: tuple[str, ...] = ()) -> str:
    dump = _clang_dump(directory, text, flags)
    assert dump is not None, flags
    return dump


def clang_layout_dump(directory: Path, text: str, flags: tuple[str, ...] = ()) -> str:
    (directory / UNIT).write_text(text)
    argv = [str(toolchain().clang), CLANG_STANDARD, *flags, *DEBUG_INFO_FLAGS, *LAYOUT_DUMP_FLAGS, "-c", UNIT, "-o", OBJECT]
    compiled = _run(argv, directory)
    assert compiled.returncode == 0, compiled.stderr
    return compiled.stdout


def clang_unit_records(directory: Path, text: str, flags: tuple[str, ...] = ()) -> ClangRecords:
    return clang_records(clang_dump(directory, text, flags))


def clang_records_unless_refused(directory: Path, text: str, flags: tuple[str, ...]) -> ClangRecords | None:
    dump = _clang_dump(directory, text, flags)
    if dump is None:
        return None
    try:
        return clang_records(dump)
    except DwarfDumpError:
        return None


def cbmc_unit_records(directory: Path, text: str, flags: tuple[str, ...] = (CBMC_STANDARD,)) -> RecordSet:
    (directory / UNIT).write_text(text)
    listed = _run([str(toolchain().cbmc), UNIT, *flags, *SHOW_SYMBOL_TABLE], directory)
    assert listed.returncode == 0, listed.stdout[-2000:]
    table = parse_symbol_table(listed.stdout)
    assert not isinstance(table, str), table
    return cbmc_records(table, str(directory))


def named(records: tuple[Record, ...], tag: str) -> Record:
    found = [record for record in records if record.tag == tag]
    assert len(found) == 1, (tag, [record.label for record in records])
    return found[0]


def layout_assertions(record: Record) -> list[str]:
    name = f"{record.kind.value} {record.tag}"
    assert record.problem is None and record.size_bits is not None, record
    lines = [f'_Static_assert(sizeof({name}) == {record.size_bits // BITS_PER_BYTE}, "size of {record.tag}");']
    for member in record.members:
        if member.named and not member.bit_field:
            assert member.bit_offset % BITS_PER_BYTE == 0, member
            lines.append(
                f"_Static_assert(__builtin_offsetof({name}, {member.dotted()}) == {member.bit_offset // BITS_PER_BYTE}, "
                f'"offset of {member.dotted()}");'
            )
        if member.named and not member.bit_field and member.bit_size:
            lines.append(
                f"_Static_assert(sizeof((({name} *)0)->{member.dotted()}) == {member.bit_size // BITS_PER_BYTE}, "
                f'"size of {member.dotted()}");'
            )
    return lines


def clang_accepts(directory: Path, text: str, flags: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
    (directory / UNIT).write_text(text)
    return _run([str(toolchain().clang), CLANG_STANDARD, *flags, "-fsyntax-only", UNIT], directory)


def cbmc_accepts(directory: Path, text: str, flags: tuple[str, ...] = (CBMC_STANDARD,)) -> subprocess.CompletedProcess[str]:
    (directory / UNIT).write_text(text)
    return _run([str(toolchain().cbmc), UNIT, *flags, *SHOW_SYMBOL_TABLE], directory)


def _executable(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | EXECUTABLE)
    return str(path)


def rewrite_dumps(ctx: BackendContext, expression: str, only: str = EVERY_OBJECT) -> None:
    script = DUMP_REWRITER.format(only=only, real=ctx.tools.dwarfdump, expression=expression)
    ctx.tools = dataclasses.replace(ctx.tools, dwarfdump=_executable(ctx.run_dir / "fake-llvm" / DWARFDUMP_NAME, script))


def rewrite_record_listings(ctx: BackendContext, rewriter: str) -> None:
    script = LISTING_REWRITER.format(marker=LAYOUT_DUMP_FLAGS[-1], real=ctx.tools.clang, rewriter=rewriter)
    ctx.tools = dataclasses.replace(ctx.tools, clang=_executable(ctx.run_dir / "fake-clang" / "clang", script))


def stall_dumps(ctx: BackendContext, seconds: int) -> None:
    script = STALLED_TOOL.format(seconds=seconds)
    ctx.tools = dataclasses.replace(ctx.tools, dwarfdump=_executable(ctx.run_dir / "fake-llvm" / DWARFDUMP_NAME, script))


def write_no_debug_objects(ctx: BackendContext) -> None:
    script = COMPILER_WRITING_NO_DEBUG_OBJECT.format(marker=DEBUG_INFO_FLAGS[-1], real=ctx.tools.clang)
    ctx.tools = dataclasses.replace(ctx.tools, clang=_executable(ctx.run_dir / "fake-clang" / "clang", script))


@dataclass(frozen=True)
class Shape:
    declarations: str
    index: str = SAFE_INDEX
    flags: tuple[str, ...] = ()
    header: str = PLAIN_HEADER
    tail: str = ""
    more_sources: tuple[tuple[str, str], ...] = ()

    @property
    def source(self) -> str:
        return tally_source(self.declarations, self.index) + self.tail

    def project(self, tmp_path: Path) -> BackendContext:
        return layout_project(
            tmp_path, source=self.source, header=self.header, flags=self.flags, more_sources=self.more_sources
        )


def without_the_unapplied_flag_step(monkeypatch) -> None:
    monkeypatch.setattr(gate_module, "unapplied_flags_problem", lambda *_: None)


def without_the_text_comparison(monkeypatch) -> None:
    monkeypatch.setattr(program_inputs_module, "_project_text", lambda *arguments: Agreement.SAME_TOKENS)
    monkeypatch.setattr(program_inputs_module, "open_order", lambda _: OpenOrder(()))


def without_the_layout_step(monkeypatch) -> None:
    without_the_unapplied_flag_step(monkeypatch)
    monkeypatch.setattr(gate_module, "check_record_layouts", lambda *_: RecordLayouts())


def without_the_operand_conversions(monkeypatch) -> None:
    monkeypatch.setattr(program_inputs_module, "_operands_converted", lambda ctx, limits, unit, *_: ReadUnit(unit.vacuity or unit.verify))
    monkeypatch.setattr(gate_module, "misread_union_problem", lambda *_: None)


def without_the_word_rule(monkeypatch) -> None:
    monkeypatch.setattr(gate_module, "check_front_end_words", lambda *_: FrontEndWords(()))


def without_the_constant_check(monkeypatch) -> None:
    monkeypatch.setattr(gate_module, "check_constants", lambda *_: {})


def without_comparing_layouts_and_constants(monkeypatch) -> None:
    without_the_layout_step(monkeypatch)
    without_the_constant_check(monkeypatch)


def without_the_record_census(monkeypatch) -> None:
    monkeypatch.setattr(record_layouts_module, "census_differences", lambda *_: [])


def without_the_target_check(monkeypatch) -> None:
    without_the_unapplied_flag_step(monkeypatch)
    monkeypatch.setattr(record_layouts_module, "compiled_for_the_modelled_target", lambda _: True)


def without_the_refusal_of_tags_clang_declares_itself(monkeypatch) -> None:
    monkeypatch.setattr(record_layouts_module, "BUILTIN_RECORD_TAGS", frozenset())


def verdict_names_every_held_problem(res: StageResult) -> None:
    held_in_order = (LAYOUT_AGREEMENT, OPERAND_AGREEMENT, UNAPPLIED_FLAGS, SHARED_MEANING, APPROVED_MEANING, CONSTANT_AGREEMENT)
    keys = [kind.detail_key for kind in held_in_order]
    assert res.summary == "; ".join(res.details[key] for key in keys if key in res.details)


def held_layout_problem(res: StageResult, fragment: str) -> None:
    problem = res.details[RECORD_LAYOUT_PROBLEM]
    assert fragment in problem, problem
    assert f"{NO_PASS_WITHOUT_LAYOUT_AGREEMENT}: {problem}" in res.details["notes"]
    assert "record_layouts" not in res.details


def names_the_layout_rule(res: StageResult, *rule_ids: str) -> None:
    others = {rule for kind, rule in RULES_HELD_BESIDE_A_LAYOUT.items() if kind.detail_key in res.details}
    assert {diagnostic.rule_id for diagnostic in res.diagnostics} == {*rule_ids} | others


def layout_error(res: StageResult, fragment: str) -> None:
    assert res.outcome is Outcome.ERROR, res.summary
    assert DISAGREEMENT in res.summary and NO_VERDICT in res.summary
    assert any(fragment in diagnostic.message for diagnostic in res.diagnostics), [d.message for d in res.diagnostics]
    names_the_layout_rule(res, RECORD_LAYOUT_RULE_ID)
    verdict_names_every_held_problem(res)
    held_layout_problem(res, DISAGREEMENT)


def layout_refusal(res: StageResult, fragment: str, rule_id: str = RECORD_CENSUS_RULE_ID) -> None:
    assert res.outcome is Outcome.ERROR, res.summary
    names_the_layout_rule(res, rule_id)
    assert fragment in res.summary and NO_COMPARISON in res.summary
    verdict_names_every_held_problem(res)
    held_layout_problem(res, fragment)


def clang_compiles(tmp_path: Path, shape: Shape, check: str = "") -> bool:
    root = tmp_path / "native"
    root.mkdir()
    (root / "w.h").write_text(shape.header)
    return clang_accepts(root, shape.source + check, shape.flags).returncode == 0


def clang_index_is_outside_the_window(tmp_path: Path, shape: Shape) -> bool:
    check = f'_Static_assert((size_t)({shape.index}) >= {WINDOW_LENGTH}, "outside the window");\n'
    return clang_compiles(tmp_path, shape, check)


def clang_runs_the_index_outside_the_window(tmp_path: Path, shape: Shape) -> bool:
    root = tmp_path / "native-run"
    root.mkdir()
    (root / "w.h").write_text(shape.header)
    (root / UNIT).write_text(shape.source + INDEX_PRINTER.format(index=shape.index))
    built = _run([str(toolchain().clang), CLANG_STANDARD, *shape.flags, UNIT, "-o", PROGRAM], root)
    assert built.returncode == 0, built.stderr
    return int(_run([str(root / PROGRAM)], root).stdout) >= WINDOW_LENGTH
