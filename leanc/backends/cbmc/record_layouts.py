from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, refusal, snapshot_cwd
from leanc.backends.cbmc.harness_definitions import cbmc_symbol_table
from leanc.backends.cbmc.program_inputs import BUILD_SUBDIR, ProgramInputs
from leanc.backends.cbmc.symbol_records import cbmc_records
from leanc.backends.clang import define_args, sandbox_visible_path
from leanc.backends.dwarf_records import DEBUG_INFO_ARGS, NO_UNIT_ADDRESS_BYTES, ClangRecords, DwarfDumpError, clang_records
from leanc.backends.layout_dump import LAYOUT_DUMP_FLAGS, LayoutDumpError, laid_out_records
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.line_control import line_control_names
from leanc.rules.preprocessor import identifiers, origin_lines
from leanc.rules.record_census import BUILTIN_RECORD_TAGS, census_differences
from leanc.rules.record_layout import (
    LayoutFinding,
    Record,
    RecordKind,
    RecordSet,
    compare_layouts,
    longest_member_before_padding,
    same_records,
    show_bits,
)
from leanc.rules.tag_spellings import spelled_tags
from leanc.toolchain.context import BackendContext
from leanc.toolchain.dwarfdump import DWARFDUMP_NAME, dwarfdump_problem

__all__ = [
    "DEBUG_INFO_FLAGS",
    "PATH_REWRITING_PREFIXES",
    "RECORD_CENSUS_RULE_ID",
    "RECORD_LAYOUT_RULE_ID",
    "RECORD_RENAMING_FLAGS",
    "RecordLayouts",
    "check_record_layouts",
    "debug_info_rewriting_flags",
]

RECORD_LAYOUT_RULE_ID = "record-layout"
RECORD_CENSUS_RULE_ID = "record-census"
CLANG_TOOL = "clang"
NOT_COMPARABLE = "the record layouts of clang and CBMC cannot be compared: {why}; no verdict is possible"
LAYOUT_DIR = "layouts"
CBMC_UNIT_DIR = "cbmc"
CLANG_UNIT_DIR = "clang"
DIRECT_OBJECT_DIR = "direct"
PROBED_OBJECT_DIR = "probed"
LISTING_OBJECT_DIR = "listed"
OBJECT_SUFFIX = ".o"
DEBUG_INFO_FLAGS = (
    "-g",
    "-gdwarf-5",
    "-gno-split-dwarf",
    "-fno-debug-types-section",
    "-fstandalone-debug",
    "-fno-eliminate-unused-debug-types",
    "-fno-lto",
    "-fembed-bitcode=off",
)
PREPROCESSED_INPUT_FLAGS = ("-w", "-x", "cpp-output")
PATH_REWRITING_PREFIXES = (
    "-fdebug-prefix-map",
    "-ffile-prefix-map",
    "-fdebug-compilation-dir",
    "-ffile-compilation-dir",
)
RECORD_RENAMING_FLAGS = frozenset({"-gcodeview"})
MODELLED_OBJECT_FORMAT = "elf64-x86-64"
MODELLED_ADDRESS_BYTES = 8
PROBE_NAME = "leanc_layout_probe"
PROBE_TAG_PREFIX = f"{PROBE_NAME}_"
PROBE_FILE = "<leanc-layout-probe>"
PROBE_LEAD = "lead"
PROBE_MEMBER = "member"
PACK_RESET = "#pragma pack()"
MAX_LISTED_FINDINGS = 3
LISTING_RUN_ALONE_FAILS = (
    "the debug-info compile of the same source succeeded, and this run adds only the options that make clang list every "
    "record it completes; with them clang lays a record out at its closing brace, before an attribute written after the "
    "brace applies, so a constant expression that depends on the size, the alignment or a member offset of such a record "
    "(a _Static_assert on a packed record) can fail in this run alone; no layout comparison is possible"
)
PRINTABLE_FROM = 0x20
CONSEQUENCE = (
    "so CBMC would check the program against other object sizes, member offsets or alignments than the compiled "
    "code has; no verdict is possible"
)
PADDED_UNION = (
    "CBMC gives the {union} declared at {place} another alignment, because its longest member `{member}` ends after {held} and the union after "
    "{size}; give `{member}` {size}, for example with a longer array"
)
_PLAIN_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class _Probe:
    name: str
    aligned: bool


@dataclass(frozen=True)
class _UnitCounts:
    cbmc_records: int
    clang_records: int
    probes: int
    alignment_probes: int


@dataclass
class RecordLayouts:
    units: dict[str, _UnitCounts] = field(default_factory=dict)

    def details(self) -> dict[str, dict[str, int]]:
        return {
            source: {
                "cbmc_records": counts.cbmc_records,
                "clang_records": counts.clang_records,
                "probes": counts.probes,
                "alignment_probes": counts.alignment_probes,
            }
            for source, counts in self.units.items()
        }


def compiled_for_the_modelled_target(records: ClangRecords) -> bool:
    addresses = (NO_UNIT_ADDRESS_BYTES, MODELLED_ADDRESS_BYTES)
    return records.object_format == MODELLED_OBJECT_FORMAT and records.address_bytes in addresses


def _probe_tag(index: int) -> str:
    return f"{PROBE_TAG_PREFIX}{index}"


def _probe_text(probes: list[_Probe]) -> str:
    lines = ["", f'# 1 "{PROBE_FILE}"', PACK_RESET]
    uses = []
    aligned = 0
    for probe in probes:
        if not probe.aligned:
            uses.append(f"(void)sizeof({probe.name});")
            continue
        lines.append(f"struct {_probe_tag(aligned)} {{ char {PROBE_LEAD}; {probe.name} {PROBE_MEMBER}; }};")
        uses.append(f"(void)sizeof(struct {_probe_tag(aligned)});")
        aligned += 1
    lines.append(f"void {PROBE_NAME}(void) {{ {' '.join(uses)} }}")
    return "\n".join(lines) + "\n"


def _within(path: str, root: str) -> bool:
    return path.startswith(root.rstrip(os.sep) + os.sep)


@dataclass
class _Unit:
    ctx: BackendContext
    limits: Limits
    source: str
    cbmc_unit: str
    clang_text: str
    invocations: list[ToolInvocation]

    @property
    def cwd(self) -> Path:
        return snapshot_cwd(self.ctx)

    @property
    def snapshot(self) -> str:
        return os.path.realpath(self.cwd)

    @property
    def probe_file(self) -> str:
        return os.path.join(self.snapshot, PROBE_FILE)

    def in_project(self, file: str | None) -> bool:
        return bool(file) and _within(os.path.realpath(file), self.snapshot)

    def shown(self, file: str | None) -> str | None:
        if file and _within(os.path.realpath(file), self.snapshot):
            return os.path.relpath(os.path.realpath(file), self.snapshot).replace(os.sep, "/")
        return file

    def where(self, record: Record) -> str:
        file = self.shown(record.file)
        return f"{file}:{record.line}" if file else "an unknown place"

    def problem(self, text: str, rule_id: str = RECORD_LAYOUT_RULE_ID) -> ToolProblem:
        return refusal(rule_id, text, location=Location(file=self.source))

    def path(self, directory: str, suffix: str = "") -> Path:
        root = Path(os.path.abspath(self.ctx.build_dir)) / BUILD_SUBDIR
        target = Path(self.cbmc_unit).relative_to(root).parts[1:]
        path = root.joinpath(LAYOUT_DIR, directory, *target)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.with_name(path.name + suffix)

    def run(self, tool: str, argv: list[str], what: str) -> ProcResult | ToolProblem:
        proc = self.ctx.run(argv, limits=self.limits, cwd=self.cwd)
        self.invocations.append(proc.to_invocation(tool, self.ctx.run_dir, self.ctx.log_name(STAGE, what)))
        return auxiliary_run_problem(what, proc, self.limits) or proc

    def compile_argv(self, input_args: tuple[str, ...], obj: Path) -> list[str]:
        spec = self.ctx.spec
        return [
            str(self.ctx.tools.clang),
            f"-std={spec.language.standard}",
            *spec.compile.flags,
            *define_args(spec.compile.defines),
            *self.ctx.include_args(),
            *DEBUG_INFO_FLAGS,
            *input_args,
            "-o",
            sandbox_visible_path(obj),
        ]

    def compiled(self, input_args: tuple[str, ...], obj: Path, what: str) -> ProcResult | ToolProblem:
        obj.unlink(missing_ok=True)
        compiled = self.run(CLANG_TOOL, self.compile_argv(input_args, obj), what)
        if isinstance(compiled, ToolProblem):
            return compiled
        if not obj.is_file():
            return ToolProblem(Outcome.ERROR, f"{what} wrote no object file")
        return compiled

    def compiled_records(self, input_args: tuple[str, ...], obj: Path, what: str, files: frozenset[str]) -> ClangRecords | ToolProblem:
        compiled = self.compiled(input_args, obj, what)
        if isinstance(compiled, ToolProblem):
            return compiled
        return self.listed_records(obj, what, files)

    def listed_records(self, obj: Path, what: str, files: frozenset[str]) -> ClangRecords | ToolProblem:
        dump_what = f"{DWARFDUMP_NAME} of {what}"
        dumped = self.run(DWARFDUMP_NAME, [str(self.ctx.tools.dwarfdump), *DEBUG_INFO_ARGS, sandbox_visible_path(obj)], dump_what)
        if isinstance(dumped, ToolProblem):
            return dumped
        try:
            records = clang_records(dumped.stdout)
        except DwarfDumpError as unreadable:
            return ToolProblem(Outcome.ERROR, f"{dump_what} cannot be read: {unreadable}")
        if not compiled_for_the_modelled_target(records):
            return self.problem(
                f"{what} wrote an object of the format {records.object_format} with {records.address_bytes}-byte addresses, not "
                f"{MODELLED_OBJECT_FORMAT} with {MODELLED_ADDRESS_BYTES}-byte addresses: the unit is compiled for another target "
                "(-m32, -m16) than the one CBMC models; no layout comparison is possible"
            )
        if records.comp_dir is None:
            return records
        if os.path.realpath(records.comp_dir) != self.snapshot:
            return self.problem(f"{what} records the compilation directory {records.comp_dir}, not the project snapshot")
        known = {os.path.normpath(os.path.join(records.comp_dir, name)) for name in files}
        stray = next((record for record in records.records if record.file and record.file not in known), None)
        if stray is not None:
            return self.problem(f"{dump_what} places {stray.label} in {stray.file}, a file no line marker of the unit names")
        return records

    def direct_records(self, files: frozenset[str]) -> ClangRecords | ToolProblem:
        what = f"the debug-info compile of {self.source}"
        records = self.compiled_records(("-c", self.source), self.path(DIRECT_OBJECT_DIR, OBJECT_SUFFIX), what, files)
        if isinstance(records, ToolProblem) or records.comp_dir is None or records.unit_name is None:
            return records
        named = os.path.normpath(os.path.join(records.comp_dir, records.unit_name))
        if named != os.path.normpath(os.path.join(self.cwd, self.source)):
            return self.problem(f"{what} names its unit {records.unit_name}, not {self.source}")
        return records

    def census_problem(self, direct: ClangRecords) -> ToolProblem | None:
        own = sorted(BUILTIN_RECORD_TAGS & identifiers(self.clang_text))
        if own:
            return self.problem(
                f"clang's preprocessed text of {self.source} spells {own[0]}, the tag of a record clang declares itself; the list "
                "of the records clang completes does not tell a record of that tag the program defines from clang's own, so "
                "the records of clang and CBMC cannot be attributed to each other; no layout comparison is possible",
                RECORD_CENSUS_RULE_ID,
            )
        what = f"the record-listing compile of {self.source}"
        listing = self.compiled((*LAYOUT_DUMP_FLAGS, "-c", self.source), self.path(LISTING_OBJECT_DIR, OBJECT_SUFFIX), what)
        if isinstance(listing, ToolProblem):
            if listing.outcome is not Outcome.ERROR:
                return listing
            return self.problem(f"{listing.summary}; {LISTING_RUN_ALONE_FAILS}", RECORD_CENSUS_RULE_ID)
        try:
            laid_out = laid_out_records(listing.stdout)
        except LayoutDumpError as unreadable:
            return ToolProblem(Outcome.ERROR, f"the record layout dump of {what} cannot be read: {unreadable}")
        absent = sorted(BUILTIN_RECORD_TAGS - {record.tag for record in laid_out})
        if absent:
            return self.problem(
                f"the record layout dump of {what} does not hold struct {absent[0]}, a record clang declares itself in every "
                "x86-64 unit: the options that make clang list the records it completes did not take effect; no layout "
                "comparison is possible",
                RECORD_CENSUS_RULE_ID,
            )
        differences = census_differences(laid_out, direct.listed)
        if not differences:
            return None
        shown = "; ".join(differences[:MAX_LISTED_FINDINGS])
        more = f" (+{len(differences) - MAX_LISTED_FINDINGS} more)" if len(differences) > MAX_LISTED_FINDINGS else ""
        return self.problem(
            f"the records clang completes in {what} and the records the debug information of {self.source} lists do not match one for "
            f"one: {shown}{more}; clang writes no debug entry for a record declared inside an expression (sizeof, _Alignof, offsetof, "
            "a cast, a compound literal), inside a parameter list or inside a function it does not emit (an unused static or inline "
            "function), and lists records it makes itself (a block descriptor), so the records of clang and CBMC cannot be attributed "
            "to each other; no layout comparison is possible",
            RECORD_CENSUS_RULE_ID,
        )

    def file_names(self, text: str) -> frozenset[str] | ToolProblem:
        controls = line_control_names(text)
        if controls.unreadable_lines or any(ord(character) < PRINTABLE_FROM for character in self.snapshot):
            where = f"line {controls.unreadable_lines[0]} of clang's preprocessed text" if controls.unreadable_lines else "the snapshot path"
            return self.problem(
                f"{where} of {self.source} names a file with a control character or an escape other than \\\\ and "
                f'\\"; {DWARFDUMP_NAME} prints file names as they are, so the debug information cannot be read safely'
            )
        return frozenset({*controls.names, PROBE_FILE})

    def project_words(self, text: str) -> set[str]:
        in_project: dict[str, bool] = {}
        words: set[str] = set()
        for line, origin in zip(text.split("\n"), origin_lines(text)):
            if origin is None:
                continue
            if origin.file not in in_project:
                in_project[origin.file] = self.in_project(os.path.join(self.cwd, origin.file))
            if in_project[origin.file]:
                words |= identifiers(line)
        return words

    def probes(self, clang: ClangRecords, text: str) -> list[_Probe] | ToolProblem:
        known, project, spelled = identifiers(text), self.project_words(text), spelled_tags(text)
        probes = []
        for name, record in {**clang.tags, **clang.typedefs}.items():
            declared = self.in_project(record.file)
            if declared and not self.nameable(name, known):
                return self.unprobed(name)
            if self.nameable(name, known) and (declared or self.spelled(name, spelled)):
                probes.append(_Probe(name, declared or name.split(" ")[-1] in project))
        for name, file in clang.objects.items():
            if not self.in_project(file):
                continue
            if not self.nameable(name, known):
                return self.unprobed(name)
            probes.append(_Probe(name, True))
        return probes

    @staticmethod
    def nameable(name: str, known: set[str]) -> bool:
        word = name.split(" ")[-1]
        return bool(_PLAIN_NAME_RE.match(word)) and word in known

    def unprobed(self, name: str) -> ToolProblem:
        word = name.split(" ")[-1]
        why = (
            "does not occur in the text CBMC analyses"
            if _PLAIN_NAME_RE.match(word)
            else "is not spelled with letters, digits and underscores only"
        )
        return self.problem(
            f"clang compiled the type name {name} that a project file of {self.source} declares, and the name {why}, "
            "so no layout probe can name it for both tools; no layout comparison is possible"
        )

    def padded_atomic_problem(self, clang: ClangRecords) -> ToolProblem | None:
        if not clang.padded_atomics:
            return None
        shown = ", ".join(clang.padded_atomics[:MAX_LISTED_FINDINGS])
        return self.problem(
            f"the editable source {self.source} declares an _Atomic type of {shown}; clang pads and aligns an _Atomic "
            "record or complex type to a lock-free size, CBMC does not, and the debug information does not carry "
            "the padded size; no layout comparison is possible"
        )

    @staticmethod
    def spelled(name: str, tags: frozenset[tuple[str, str]]) -> bool:
        keyword, _, word = name.rpartition(" ")
        return not keyword or (keyword, word) in tags

    def probed_clang_records(self, direct: ClangRecords, probe_text: str, files: frozenset[str]) -> ClangRecords | ToolProblem:
        unit = self.path(CLANG_UNIT_DIR)
        unit.write_text(self.clang_text + probe_text, encoding="utf-8")
        what = f"the debug-info compile of clang's preprocessed text of {self.source}"
        input_args = (*PREPROCESSED_INPUT_FLAGS, "-c", sandbox_visible_path(unit))
        records = self.compiled_records(input_args, self.path(PROBED_OBJECT_DIR, OBJECT_SUFFIX), what, files)
        if isinstance(records, ToolProblem):
            return records
        if not records.has_unit:
            return self.problem(f"{what} holds no compile unit, although it defines the layout probe")
        odd = same_records(direct.records, [record for record in records.records if not self.is_probe(record)])
        own_tags = {name for name, record in records.tags.items() if not self.is_probe(record)}
        same_names = set(direct.typedefs) == set(records.typedefs) and set(direct.objects) == set(records.objects)
        if odd is not None or not same_names or set(direct.tags) != own_tags:
            which = f"{odd.label} at {self.where(odd)}" if odd is not None else "its file-scope type names"
            return self.problem(f"{what} holds other records than the compile of the source itself ({which}); no layout comparison is possible")
        return records

    def is_probe(self, record: Record) -> bool:
        named = record.tag is not None and record.tag.startswith(PROBE_TAG_PREFIX)
        return named and bool(record.file) and os.path.realpath(record.file) == self.probe_file

    def cbmc_record_set(self, text: str, probe_text: str) -> RecordSet | ToolProblem:
        unit = self.path(CBMC_UNIT_DIR)
        unit.write_text(text + probe_text, encoding="utf-8")
        label = f"record layouts of {self.source}"
        table = cbmc_symbol_table(self.ctx, self.limits, (sandbox_visible_path(unit),), label, self.invocations)
        return table if isinstance(table, ToolProblem) else cbmc_records(table, str(self.cwd))

    def alignment(self, record: Record | None) -> int | None:
        if record is None or record.problem is not None:
            return None
        return next((member.bit_offset for member in record.members if member.path == (PROBE_MEMBER,)), None)

    def probe_findings(self, probes: list[_Probe], cbmc: RecordSet, clang: ClangRecords) -> dict[str, str]:
        ours = {record.tag: record for record in cbmc.records if self.is_probe(record)}
        tags = {(record.kind, record.tag) for record in cbmc.records}
        texts: dict[str, str] = {}
        aligned = 0
        for probe in probes:
            if not probe.aligned:
                if not self.cbmc_knows(probe.name, tags, cbmc, clang):
                    texts[probe.name] = f"{probe.name} is named in a layout probe, and CBMC's symbol table still does not list it"
                continue
            tag = _probe_tag(aligned)
            aligned += 1
            left, right = self.alignment(ours.get(tag)), self.alignment(clang.tags.get(f"{RecordKind.STRUCT.value} {tag}"))
            if left is None or right is None:
                texts[tag] = f"the alignment of {probe.name} cannot be read from both tools"
            elif left != right:
                texts[tag] = f"the alignment of {probe.name} is {show_bits(left)} for CBMC, {show_bits(right)} for clang"
        return texts

    @staticmethod
    def cbmc_knows(name: str, tags: set[tuple[RecordKind, str | None]], cbmc: RecordSet, clang: ClangRecords) -> bool:
        kind, _, tag = name.rpartition(" ")
        if kind:
            return (RecordKind(kind), tag) in tags
        return name in cbmc.typedefs or clang.typedefs[name].identity in {record.identity for record in cbmc.records}

    def finding_text(self, finding: LayoutFinding, probed: dict[str, str]) -> str:
        record = finding.record
        if self.is_probe(record):
            return f"the layout probe of {probed.get(record.tag or '', record.label)}: {finding.detail}"
        named = f"typedef {finding.typedef} ({record.label})" if finding.typedef else record.label
        return f"{named} declared at {self.where(record)}: {finding.detail}"

    def diagnostic(self, text: str, record: Record | None = None) -> Diagnostic:
        location = Location(file=self.source)
        if record is not None and record.file and not self.is_probe(record):
            location = Location(file=self.shown(record.file), line=record.line)
        return Diagnostic(tool=TOOL, rule_id=RECORD_LAYOUT_RULE_ID, severity="error", message=text, location=location)

    def difference_problem(self, probes: list[_Probe], cbmc: RecordSet, clang: ClangRecords) -> ToolProblem | None:
        aligned = [probe.name for probe in probes if probe.aligned]
        probed = {_probe_tag(index): name for index, name in enumerate(aligned)}
        reported = self.probe_findings(probes, cbmc, clang)
        diagnostics = [self.diagnostic(text) for text in reported.values()]
        for finding in compare_layouts(cbmc, RecordSet(clang.records, clang.typedefs), lambda record: self.in_project(record.file)):
            if not (self.is_probe(finding.record) and finding.record.tag in reported):
                diagnostics.append(self.diagnostic(self.finding_text(finding, probed), finding.record))
        if not diagnostics:
            return None
        shown = "; ".join(diagnostic.message for diagnostic in diagnostics[:MAX_LISTED_FINDINGS])
        more = f" (+{len(diagnostics) - MAX_LISTED_FINDINGS} more)" if len(diagnostics) > MAX_LISTED_FINDINGS else ""
        summary = (
            f"clang and CBMC do not agree on the record layouts of the editable source {self.source}: {shown}{more}; {CONSEQUENCE}"
        )
        return ToolProblem(Outcome.ERROR, "; ".join([summary, *islice(self.advice(clang.records), 1)]), diagnostics)

    def advice(self, records: Iterable[Record]) -> Iterator[str]:
        for union in records:
            longest = longest_member_before_padding(union) if self.in_project(union.file) else None
            if longest is not None:
                member, end = longest
                sizes = {"held": show_bits(end), "size": show_bits(union.size_bits)}
                yield PADDED_UNION.format(union=union.label, place=self.where(union), member=member, **sizes)

    def compared(self) -> _UnitCounts | ToolProblem:
        files = self.file_names(self.clang_text)
        if isinstance(files, ToolProblem):
            return files
        direct = self.direct_records(files)
        if isinstance(direct, ToolProblem):
            return direct
        unlisted = self.census_problem(direct)
        if unlisted is not None:
            return unlisted
        atomic = self.padded_atomic_problem(direct)
        if atomic is not None:
            return atomic
        text = Path(self.cbmc_unit).read_text(encoding="utf-8")
        probes = self.probes(direct, text)
        if isinstance(probes, ToolProblem):
            return probes
        probe_text = _probe_text(probes)
        clang = self.probed_clang_records(direct, probe_text, files)
        if isinstance(clang, ToolProblem):
            return clang
        cbmc = self.cbmc_record_set(text, probe_text)
        if isinstance(cbmc, ToolProblem):
            return cbmc
        different = self.difference_problem(probes, cbmc, clang)
        if different is not None:
            return different
        return _UnitCounts(len(cbmc.records), len(clang.records), len(probes), sum(probe.aligned for probe in probes))


def debug_info_rewriting_flags(flags: list[str]) -> list[str]:
    return [flag for flag in flags if flag.startswith(PATH_REWRITING_PREFIXES) or flag in RECORD_RENAMING_FLAGS]


def _toolchain_problem(ctx: BackendContext) -> str | None:
    if not ctx.tools.clang:
        return "clang is not available to compile the record layouts CBMC's are compared with"
    tools = ctx.tools
    return dwarfdump_problem(tools.dwarfdump, tools.dwarfdump_version, tools.clang_version)


def check_record_layouts(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> RecordLayouts | ToolProblem:
    unusable = _toolchain_problem(ctx)
    if unusable is not None:
        return ToolProblem(Outcome.ERROR, NOT_COMPARABLE.format(why=unusable))
    rewriting = debug_info_rewriting_flags(ctx.spec.compile.flags)
    if rewriting:
        why = (
            f"compile.flags {', '.join(rewriting)} rewrite the file names or the record names in clang's debug "
            "information, so the records clang compiled cannot be attributed to the project's declarations"
        )
        return refusal(RECORD_LAYOUT_RULE_ID, NOT_COMPARABLE.format(why=why))
    layouts = RecordLayouts()
    views = {view.unit.source: view for view in inputs.clang_views}
    for source, cbmc_unit in inputs.editable:
        counts = _Unit(ctx, limits, source, cbmc_unit, views[source].own_text, invocations).compared()
        if isinstance(counts, ToolProblem):
            return counts
        layouts.units[source] = counts
    return layouts
