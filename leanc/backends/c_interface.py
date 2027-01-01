from __future__ import annotations

import json
import os
import posixpath
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any

from leanc.backends.clang import define_args
from leanc.backends.cbmc.compile_flags import CBMC_DEFAULT_MODE, CBMC_PREPROCESSOR_STANDARDS, translate_compile_options
from leanc.backends.native_definitions import (
    NATIVE_COMPILE,
    NATIVE_SYMBOLS,
    READABLE_OBJECT_FORMATS,
    DriverSymbols,
    NativeProgram,
    driver_label,
    native_drivers,
)
from leanc.backends.object_tools import NM_CANDIDATES, first_tool, object_format
from leanc.backends.sanitizer.build import BASE_FLAGS, SAVE_TEMPS_PREFIXES
from leanc.backends.sanitizer.driver_object import StepRun, driver_object
from leanc.backends.syntax_trees import AST_DUMP_FLAGS, file_role
from leanc.foundation.models import ToolInvocation
from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.text import safe_name
from leanc.lang.clang_ast import (
    ClangAstError,
    FileRole,
    UnitAstFacts,
    implicit_builtin_names,
    top_level_declared_names,
    unit_ast_facts,
)
from leanc.rules.c_symbols import (
    ProtectedInterface,
    SymbolInterface,
    protected_interface,
    unit_interface,
)
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS_VERSION
from leanc.rules.system_spans import system_only_text
from leanc.toolchain.context import BackendContext
from leanc.toolchain.tools import find_tool

__all__ = [
    "INTERFACE_MAX_OUTPUT_BYTES",
    "InterfaceCollection",
    "TrustedFile",
    "collect_approved_library_facts",
    "collect_c_interface",
]

INTERFACE_STEP = "interface"
INTERFACE_OUTPUT_DIR = "interface"
MIB = 1024 * 1024
INTERFACE_MAX_OUTPUT_BYTES = 512 * MIB
OUTPUT_CAP_EXCEEDED = (
    f"its output exceeds Lean C's {INTERFACE_MAX_OUTPUT_BYTES // MIB} MiB cap; clang's JSON AST indents every nesting "
    "level, so a deeply nested expression (a sum of more than about a thousand terms) grows it quadratically: split "
    "such expressions into smaller ones or helper functions"
)
HARNESS_MACROS = ("-D__CPROVER__",)
SYSTEM_TU_FLAGS = ("-x", "cpp-output", "-w")
STDIN_SOURCE = "-"
SYNTAX_SUFFIX = ".syntax"
RAW_SUFFIX = ".json"
COMPILER_NAME = "clang"
UNIT_AST = "AST"
PREPROCESS = "preprocessing"
SYSTEM_AST = "system-header AST"
BUILTIN_PROBE = "built-in probe"
BUILTIN_PROBE_LABEL = "the names protected headers declare"
APPROVED_PROBE_LABEL = "the names the approved programs need"
BUILTIN_PROBE_FLAGS = ("-undef", "-fno-gnu-keywords", "-fno-asm", "-x", "c", "-w")
BUILTIN_PROBE_OUTPUT = "builtin-probe"
NO_COMPILER = "clang not found: cannot collect the protected-header interface facts"
TRUSTED_FILE_PURPOSE = "Lean C reads the declarations of the system headers it includes as library names"
COMPILE_LIMIT = " after {limit_s:g} s (compile.timeout_s times the timeout scale)"
NATIVE_PURPOSE = (
    "Lean C reads which names it defines, because the native program takes every name the editable code imports and the "
    "project does not define from a system library, and an editable definition replaces a weak or common one"
)
NO_NM = f"nm / llvm-nm not found: cannot read the names a native driver defines ({NATIVE_PURPOSE})"
NO_NATIVE_PROGRAM = "the spec has no native program (no tests.driver, no lean.vectors.driver)"


class TrustedFile(Enum):
    HARNESS = "verification harness"
    INDUCTIVE_HARNESS = "inductive harness"
    DRIVER = "test driver"


class TrustedView(Enum):
    LANGUAGE_STANDARD = "language standard"
    CBMC_GNU_MODE = "CBMC gnu mode"


CBMC_HARNESSES = frozenset({TrustedFile.HARNESS, TrustedFile.INDUCTIVE_HARNESS})
NEVER_REVIEWED_TRUSTED_FILES = frozenset({TrustedFile.INDUCTIVE_HARNESS})
TRUSTED_VIEWS: dict[TrustedFile, tuple[TrustedView, ...]] = {
    TrustedFile.HARNESS: (TrustedView.LANGUAGE_STANDARD, TrustedView.CBMC_GNU_MODE),
    TrustedFile.INDUCTIVE_HARNESS: (TrustedView.LANGUAGE_STANDARD, TrustedView.CBMC_GNU_MODE),
    TrustedFile.DRIVER: (TrustedView.LANGUAGE_STANDARD,),
}


class _ProtectedFiles:
    def __init__(self, snapshot: Path, headers: list[str]) -> None:
        self.snapshot = snapshot
        self.protected = frozenset(Path(os.path.realpath(snapshot / header)) for header in headers)
        self.roles: dict[str, FileRole] = {}
        self.contents: dict[str, bytes] = {}

    def role(self, path: str) -> FileRole:
        if path not in self.roles:
            self.roles[path] = file_role(path, self.snapshot, self.protected)
        return self.roles[path]

    def bytes_of(self, path: str) -> bytes:
        if self.role(path) is not FileRole.PROTECTED:
            raise ClangAstError(f"{path} is not a protected header, so Lean C does not read it")
        if path not in self.contents:
            joined = posixpath.normpath(posixpath.join(str(self.snapshot), path))
            self.contents[path] = Path(os.path.realpath(joined)).read_bytes()
        return self.contents[path]


@dataclass
class InterfaceCollection:
    expected_units: tuple[str, ...]
    units: dict[str, UnitAstFacts] = field(default_factory=dict)
    trusted: dict[TrustedFile, frozenset[str]] = field(default_factory=dict)
    unit_gnu_system: dict[str, frozenset[str]] = field(default_factory=dict)
    gnu_builtins: frozenset[str] | None = None
    expected_trusted: tuple[TrustedFile, ...] = ()
    native: dict[str, DriverSymbols] | None = None
    invocations: list[ToolInvocation] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    timeouts: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    resolved: ProtectedInterface | None = None

    @property
    def complete(self) -> bool:
        return self.facts_complete and self.native is not None

    @property
    def facts_complete(self) -> bool:
        return (
            not self.problems
            and not self.timeouts
            and set(self.units) == set(self.expected_units)
            and set(self.unit_gnu_system) == set(self.expected_units)
            and self.gnu_builtins is not None
            and set(self.trusted) == set(self.expected_trusted)
        )

    def interface(self) -> ProtectedInterface | None:
        return self.protected() if self.complete else None

    def protected(self) -> ProtectedInterface | None:
        if not self.facts_complete:
            return None
        if self.resolved is None:
            self.resolved = protected_interface(
                self.units,
                self.trusted.get(TrustedFile.HARNESS, frozenset()),
                self.trusted.get(TrustedFile.DRIVER, frozenset()),
                frozenset().union(*self.unit_gnu_system.values()),
                self.gnu_builtins or frozenset(),
                self.trusted.get(TrustedFile.INDUCTIVE_HARNESS, frozenset()),
            )
        return self.resolved

    def for_unit(self, rel: str) -> SymbolInterface | None:
        interface = self.interface()
        if interface is None:
            return None
        native = self.native or {}
        return unit_interface(
            interface,
            self.units[rel],
            {label: symbols.defined for label, symbols in native.items()},
            {label: symbols.replaceable for label, symbols in native.items()},
        )


def _trusted_files(ctx: BackendContext) -> dict[TrustedFile, str]:
    spec = ctx.spec
    files: dict[TrustedFile, str] = {}
    if spec.verification is not None and spec.verification.harness:
        files[TrustedFile.HARNESS] = spec.verification.harness
    if spec.inductive is not None:
        files[TrustedFile.INDUCTIVE_HARNESS] = spec.inductive.harness
    if spec.tests.driver:
        files[TrustedFile.DRIVER] = spec.tests.driver
    return files


def unit_ast_argv(compiler: str, ctx: BackendContext, rel: str, output: Path) -> list[str]:
    spec = ctx.spec
    return [
        compiler,
        f"-std={spec.language.standard}",
        *(flag for flag in spec.compile.flags if not flag.startswith(SAVE_TEMPS_PREFIXES)),
        *define_args(spec.compile.defines),
        *ctx.include_args(),
        *AST_DUMP_FLAGS,
        "-o",
        os.path.realpath(output),
        rel,
    ]


def cbmc_gnu_standard(ctx: BackendContext) -> str:
    translation = translate_compile_options(ctx.spec.compile, ctx.spec.language.standard)
    mode = translation.standard_mode.flag if translation.standard_mode else CBMC_DEFAULT_MODE
    return CBMC_PREPROCESSOR_STANDARDS[mode]


def view_standard_args(ctx: BackendContext, view: TrustedView) -> tuple[str, ...]:
    if view is TrustedView.CBMC_GNU_MODE:
        return (f"-std={cbmc_gnu_standard(ctx)}",)
    return ()


def trusted_preprocess_argv(
    compiler: str, ctx: BackendContext, rel: str, trusted: TrustedFile, view: TrustedView = TrustedView.LANGUAGE_STANDARD
) -> list[str]:
    spec = ctx.spec
    build_flags = BASE_FLAGS if trusted is TrustedFile.DRIVER else ()
    macros = HARNESS_MACROS if trusted in CBMC_HARNESSES else ()
    return [
        compiler,
        f"-std={spec.language.standard}",
        *build_flags,
        *spec.compile.flags,
        *view_standard_args(ctx, view),
        *define_args(spec.compile.defines),
        *ctx.include_args(),
        f"-I{os.path.realpath(ctx.include_dir)}",
        *macros,
        "-E",
        rel,
    ]


def unit_gnu_preprocess_argv(compiler: str, ctx: BackendContext, rel: str) -> list[str]:
    spec = ctx.spec
    return [
        compiler,
        f"-std={spec.language.standard}",
        *(flag for flag in spec.compile.flags if not flag.startswith(SAVE_TEMPS_PREFIXES)),
        *view_standard_args(ctx, TrustedView.CBMC_GNU_MODE),
        *define_args(spec.compile.defines),
        *ctx.include_args(),
        *HARNESS_MACROS,
        "-E",
        rel,
    ]


def builtin_probe_text(names: frozenset[str]) -> bytes:
    return "".join(f"void {name}(void);\n" for name in sorted(names)).encode("utf-8")


def builtin_probe_argv(compiler: str, ctx: BackendContext, output: Path) -> list[str]:
    return [
        compiler,
        f"-std={cbmc_gnu_standard(ctx)}",
        *BUILTIN_PROBE_FLAGS,
        *AST_DUMP_FLAGS,
        "-o",
        os.path.realpath(output),
        STDIN_SOURCE,
    ]


def system_ast_argv(
    compiler: str, ctx: BackendContext, output: Path, view: TrustedView = TrustedView.LANGUAGE_STANDARD
) -> list[str]:
    standard = cbmc_gnu_standard(ctx) if view is TrustedView.CBMC_GNU_MODE else ctx.spec.language.standard
    return [
        compiler,
        f"-std={standard}",
        *SYSTEM_TU_FLAGS,
        *AST_DUMP_FLAGS,
        "-o",
        os.path.realpath(output),
        STDIN_SOURCE,
    ]


def unit_stem(rel: str) -> str:
    return f"unit-{rel}"


def trusted_stem(trusted: TrustedFile, rel: str) -> str:
    return f"{trusted.name.lower()}-{rel}"


class _Collector:
    def __init__(
        self,
        ctx: BackendContext,
        compiler: str,
        limits: Limits,
        stage: str,
        snapshot: Path,
        expected_units: tuple[str, ...] | None = None,
    ) -> None:
        self.ctx = ctx
        self.compiler = compiler
        self.limits = Limits(timeout_s=limits.timeout_s, max_output_bytes=INTERFACE_MAX_OUTPUT_BYTES)
        self.snapshot = snapshot
        self.files = _ProtectedFiles(snapshot, ctx.spec.sources.headers)
        self.output_dir = ctx.build_dir / INTERFACE_OUTPUT_DIR
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir = ctx.raw_dir / stage
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.result = InterfaceCollection(
            expected_units=tuple(ctx.spec.sources.editable) if expected_units is None else expected_units,
            expected_trusted=tuple(_trusted_files(ctx)),
        )
        self.result.details.update({"checked": False, "argv": {}, "raw": []})

    def start_ahead(self, trusted_files: dict[TrustedFile, str]) -> None:
        for rel in self.result.expected_units:
            self.ctx.ahead(unit_ast_argv(self.compiler, self.ctx, rel, self.unit_output(rel)), limits=self.limits, cwd=self.snapshot)
            argv = unit_gnu_preprocess_argv(self.compiler, self.ctx, rel)
            self.start_system_names(argv, TrustedView.CBMC_GNU_MODE, unit_stem(rel))
        for trusted, rel in trusted_files.items():
            for view in TRUSTED_VIEWS[trusted]:
                argv = trusted_preprocess_argv(self.compiler, self.ctx, rel, trusted, view)
                self.start_system_names(argv, view, trusted_stem(trusted, rel))

    def start_system_names(self, argv: list[str], view: TrustedView, stem: str) -> None:
        options = {"limits": self.limits, "cwd": self.snapshot}

        def syntax_tree(preprocessed: ProcResult) -> None:
            argv = system_ast_argv(self.compiler, self.ctx, self.system_output(view, stem), view)
            self.ctx.ahead(argv, stdin_data=self.system_text(preprocessed.stdout), **options)

        self.ctx.ahead(argv, syntax_tree, **options)

    def unit_output(self, rel: str) -> Path:
        return self.output_dir / f"{safe_name(rel)}{SYNTAX_SUFFIX}"

    def system_output(self, view: TrustedView, stem: str) -> Path:
        return self.output_dir / f"{safe_name(view.name.lower() + '-' + stem)}{SYNTAX_SUFFIX}"

    def system_text(self, preprocessed: str) -> bytes:
        return system_only_text(preprocessed, self.files.role).encode("utf-8", "surrogateescape")

    def run(self, what: str, label: str, argv: list[str], stdin: bytes | None = None, tool: str = COMPILER_NAME) -> str | None:
        return self.usable_output(what, label, self.completed(what, label, argv, stdin, tool))

    def completed(
        self,
        what: str,
        label: str,
        argv: list[str],
        stdin: bytes | None = None,
        tool: str = COMPILER_NAME,
        limits: Limits | None = None,
    ) -> ProcResult:
        self.result.details["argv"][f"{what} {label}"] = argv
        proc = self.ctx.run(argv, limits=limits or self.limits, cwd=self.snapshot, stdin_data=stdin)
        self.result.invocations.append(proc.to_invocation(tool))
        self.record(what, label, proc)
        return proc

    def usable_output(self, what: str, label: str, proc: ProcResult, limit: str = "") -> str | None:
        if proc.timed_out:
            self.result.timeouts.append(f"{INTERFACE_STEP} facts: {what} of {label} timed out{limit}")
            return None
        if not proc.ok or proc.output_truncated:
            reason = proc.error or (OUTPUT_CAP_EXCEEDED if proc.output_truncated else f"exit {proc.exit_code}")
            self.result.problems.append(
                f"{INTERFACE_STEP} facts: {what} of {label} failed ({reason}): {redacted_excerpt(proc.stderr)}"
            )
            return None
        return proc.stdout

    def record(self, what: str, label: str, proc: ProcResult) -> None:
        raw = self.raw_dir / f"{INTERFACE_STEP}-{len(self.result.details['raw']):02d}-{safe_name(what + '-' + label)}{RAW_SUFFIX}"
        summary = {"argv": proc.argv, "exit_code": proc.exit_code, "stdout_bytes": len(proc.stdout), "stderr": redacted_excerpt(proc.stderr)}
        raw.write_text(json.dumps(summary, indent=1), encoding="utf-8")
        self.result.details["raw"].append(self.ctx.relrun(raw))

    def unreadable(self, what: str, label: str, error: ClangAstError) -> None:
        self.result.problems.append(f"{INTERFACE_STEP} facts: {what} of {label} printed an AST Lean C cannot read ({error})")

    def unit(self, rel: str) -> None:
        if not (self.snapshot / rel).is_file():
            self.result.problems.append(f"{INTERFACE_STEP} facts: editable source {rel} is missing from the snapshot")
            return
        dump = self.run(UNIT_AST, rel, unit_ast_argv(self.compiler, self.ctx, rel, self.unit_output(rel)))
        if dump is None:
            return
        try:
            self.result.units[rel] = unit_ast_facts(dump, self.files.role, self.files.bytes_of)
        except ClangAstError as error:
            self.unreadable(UNIT_AST, rel, error)
            return
        label = f"{rel} ({TrustedView.CBMC_GNU_MODE.value})"
        names = self.system_names(label, unit_gnu_preprocess_argv(self.compiler, self.ctx, rel), TrustedView.CBMC_GNU_MODE, unit_stem(rel))
        if names is not None:
            self.result.unit_gnu_system[rel] = names

    def trusted(self, trusted: TrustedFile, rel: str) -> None:
        label = f"{trusted.value} {rel}"
        if not (self.snapshot / rel).is_file():
            self.result.problems.append(f"{INTERFACE_STEP} facts: {label} is missing from the snapshot ({TRUSTED_FILE_PURPOSE})")
            return
        names: set[str] = set()
        for view in TRUSTED_VIEWS[trusted]:
            found = self.trusted_view(trusted, rel, view)
            if found is None:
                return
            names |= found
        self.result.trusted[trusted] = frozenset(names)

    def trusted_view(self, trusted: TrustedFile, rel: str, view: TrustedView) -> frozenset[str] | None:
        label = f"{trusted.value} {rel} ({view.value})"
        argv = trusted_preprocess_argv(self.compiler, self.ctx, rel, trusted, view)
        names = self.system_names(label, argv, view, trusted_stem(trusted, rel))
        if names is None:
            self.result.problems.append(f"{INTERFACE_STEP} facts: {label} is needed even when its gate does not run: {TRUSTED_FILE_PURPOSE}")
        return names

    def system_names(self, label: str, argv: list[str], view: TrustedView, stem: str) -> frozenset[str] | None:
        preprocessed = self.run(PREPROCESS, label, argv)
        if preprocessed is None:
            return None
        text = self.system_text(preprocessed)
        del preprocessed
        dump = self.run(SYSTEM_AST, label, system_ast_argv(self.compiler, self.ctx, self.system_output(view, stem), view), stdin=text)
        if dump is None:
            return None
        try:
            return top_level_declared_names(dump)
        except ClangAstError as error:
            self.unreadable(SYSTEM_AST, label, error)
            return None

    def builtin_probe(self) -> None:
        if set(self.result.units) != set(self.result.expected_units):
            return
        declared = frozenset().union(*(facts.protected_declared for facts in self.result.units.values()))
        self.probe_builtins(declared, BUILTIN_PROBE_LABEL)

    def probe_builtins(self, names: frozenset[str], label: str) -> None:
        if not names:
            self.result.gnu_builtins = frozenset()
            return
        output = self.output_dir / f"{BUILTIN_PROBE_OUTPUT}{SYNTAX_SUFFIX}"
        argv = builtin_probe_argv(self.compiler, self.ctx, output)
        dump = self.run(BUILTIN_PROBE, label, argv, stdin=builtin_probe_text(names))
        if dump is None:
            return
        try:
            self.result.gnu_builtins = implicit_builtin_names(dump)
        except ClangAstError as error:
            self.unreadable(BUILTIN_PROBE, label, error)

    def native_definitions(self) -> None:
        if not self.result.facts_complete:
            return
        drivers = native_drivers(self.ctx.spec)
        details: dict[str, Any] = {"drivers": {driver_label(rel, programs): rel for rel, programs in drivers.items()}}
        self.result.details["native_definitions"] = details
        if not drivers:
            details["collected"] = NO_NATIVE_PROGRAM
            self.result.native = {}
            return
        if first_tool(NM_CANDIDATES, find_tool) is None:
            self.result.problems.append(f"{INTERFACE_STEP} facts: {NO_NM}")
            return
        native: dict[str, DriverSymbols] = {}
        for rel, programs in drivers.items():
            symbols = self.driver_definitions(rel, programs)
            if symbols is None:
                return
            native[driver_label(rel, programs)] = symbols
        details["collected"] = {label: len(symbols.defined) for label, symbols in native.items()}
        self.result.native = native

    def driver_compile(self, label: str) -> StepRun:
        limits = replace(self.limits, timeout_s=self.ctx.timeout(self.ctx.spec.compile.timeout_s))

        def run(_: str, argv: list[str], **options) -> ProcResult:
            proc = self.completed(NATIVE_COMPILE, label, argv, limits=limits)
            self.usable_output(NATIVE_COMPILE, label, proc, COMPILE_LIMIT.format(limit_s=limits.timeout_s))
            return proc

        return run

    def driver_listing(self, label: str) -> StepRun:
        def run(what: str, argv: list[str], *, tool: str) -> ProcResult:
            proc = self.completed(what, label, argv, tool=tool)
            self.usable_output(what, label, proc)
            return proc

        return run

    def driver_definitions(self, rel: str, programs: tuple[NativeProgram, ...]) -> DriverSymbols | None:
        label = driver_label(rel, programs)
        if not (self.snapshot / rel).is_file():
            self.result.problems.append(f"{INTERFACE_STEP} facts: {label} is missing from the snapshot ({NATIVE_PURPOSE})")
            return None
        driver = driver_object(self.ctx, self.compiler, rel)
        if not driver.build(self.driver_compile(label)).ok:
            return None
        fmt = object_format(str(driver.path))
        if fmt not in READABLE_OBJECT_FORMATS:
            self.result.problems.append(f"{INTERFACE_STEP} facts: {NATIVE_COMPILE} of {label} is {fmt}, not a machine-code object file")
            return None
        symbols = driver.read_symbols(self.driver_listing(label))
        if symbols is None and not self.result.problems and not self.result.timeouts:
            self.result.problems.append(f"{INTERFACE_STEP} facts: {NATIVE_SYMBOLS} of {label} printed lines Lean C cannot read")
        return symbols

    def summarize(self) -> None:
        interface = self.result.interface()
        details = self.result.details
        details["checked"] = interface is not None
        details["library_sources"] = {
            "cbmc_models": CBMC_LIBRARY_MODELS_VERSION,
            "installed_cbmc": self.ctx.tools.cbmc_version,
            **{trusted.name.lower(): len(names) for trusted, names in self.result.trusted.items()},
            "editable_cbmc_gnu_mode": {rel: len(names) for rel, names in self.result.unit_gnu_system.items()},
        }
        if interface is None:
            return
        details["project_api"] = sorted(interface.project_api)
        details["header_called"] = {
            rel: sorted(unit.header_called) for rel in self.result.units if (unit := self.result.for_unit(rel))
        }


def collect_c_interface(
    ctx: BackendContext, compiler: str | None, limits: Limits, stage: str, snapshot: Path
) -> InterfaceCollection:
    if not compiler:
        collection = InterfaceCollection(expected_units=tuple(ctx.spec.sources.editable))
        collection.problems.append(NO_COMPILER)
        collection.details.update({"checked": False})
        return collection
    collector = _Collector(ctx, compiler, limits, stage, snapshot)
    collector.start_ahead(_trusted_files(ctx))
    for rel in ctx.spec.sources.editable:
        collector.unit(rel)
    collector.builtin_probe()
    for trusted, rel in _trusted_files(ctx).items():
        collector.trusted(trusted, rel)
    collector.native_definitions()
    collector.summarize()
    return collector.result


def collect_approved_library_facts(
    ctx: BackendContext,
    compiler: str | None,
    limits: Limits,
    stage: str,
    read_files: frozenset[str],
    probe_names: frozenset[str],
) -> InterfaceCollection:
    if not compiler:
        collection = InterfaceCollection(expected_units=())
        collection.problems.append(NO_COMPILER)
        return collection
    collector = _Collector(ctx, compiler, limits, stage, ctx.snapshot_dir, expected_units=())
    files = {
        trusted: rel
        for trusted, rel in _trusted_files(ctx).items()
        if rel in read_files and trusted not in NEVER_REVIEWED_TRUSTED_FILES
    }
    collector.result.expected_trusted = tuple(files)
    for trusted, rel in files.items():
        collector.trusted(trusted, rel)
    collector.probe_builtins(probe_names, APPROVED_PROBE_LABEL)
    return collector.result
