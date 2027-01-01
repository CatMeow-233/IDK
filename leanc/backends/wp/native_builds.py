from __future__ import annotations

import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.sanitizer.build import instrumented_compile_flags
from leanc.backends.sanitizer.plan import find_llvm_symbolizer, sanitizer_env, sanitizer_plan
from leanc.backends.sanitizer.runtime_reports import RSS_LIMIT_RULE, parse_sanitizer_findings
from leanc.backends.wp.argv import ENUM_TYPES_FLAG, preprocessor_define_args
from leanc.backends.wp.e_acsl_code import GENERATED_PREFIX, may_be_misread, with_exact_arithmetic
from leanc.backends.wp.gate_state import WpGate
from leanc.foundation.runner import MIB, Limits, ProcResult
from leanc.foundation.sandbox import SandboxMounts
from leanc.rules.acsl import TargetContract, find_annotations, target_contracts
from leanc.toolchain.context import leanc_runtime_dir

E_ACSL_COMPILER = "e-acsl-gcc"
E_ACSL_TEST = "e-acsl-test"
CHECKED, SANITIZED = "checked", "sanitized"
EXPIRED = "the time for this check was used up"
KEEPS_ARRAY_READS = "--no-constfold"
STOPS_AT_AN_OVERFLOW = "-fsanitize=signed-integer-overflow -fsanitize-undefined-trap-on-error"
WARNS_ABOUT_SIGNS = "-Wsign-compare -Wsign-conversion"
WARNING_RE = re.compile(rf"/{CHECKED}\.c:(\d+):\d+: warning: .*\[-W(?:sign-|int-conversion)")
KEEPS_BEHAVIORS_ABOUT_NAN = "-warn-special-float none"
ENDS_ON_BOOLEAN_CELLS = "-no-warn-invalid-bool"
TERMS = "is_finite|is_NaN|valid_string|valid_read_string"
TERMS_FOR_INTEGERS = "min|max|abs"
FLOATING_RE = re.compile(r"\b(?:float|double|real)\b")
NEGATIVE_REAL_RE = re.compile(r"((?:[(,=<>&|?:!{]|\b(?:requires|ensures|assumes|invariant|assert)\b)\s*)-\s*(\d+\.\d*(?:[eE][-+]?\d+)?[fFlL]?)")
WORDS_E_ACSL_LACKS = """\
#define _Float32 float
#define _Float32x double
#define _Float64 double
#define _Float64x long double
#define _Float128 long double
#define leanc_min(a, b) ((a) <= (b) ? (a) : (b))
#define leanc_max(a, b) ((a) >= (b) ? (a) : (b))
#define leanc_abs(a) ((a) >= 0 ? (a) : -(a))
#define leanc_is_finite(x) ((x) - (x) == 0.0)
#define leanc_is_NaN(x) ((x) - (x) != 0.0)
#define leanc_ends(s) (\\exists integer leanc_i; 0 <= leanc_i < \\block_length(s) - \\offset(s) && (s)[leanc_i] == 0)
#define leanc_valid_read_string(s) (\\valid_read(s) && leanc_ends(s))
#define leanc_valid_string(s) (\\valid(s) && leanc_ends(s))
"""
CHECK_RE = (
    r'\.kind = "Precondition";\s*\w+\.pred_txt = "((?!all behaviors |complete|disjoint)(?:[^"\\]|\\.)*)";'
    r'\s*\w+\.file = "([^"]*)";\s*\w+\.fct = "{function}";\s*\w+\.line = (\d+);'
)
PLAN = sanitizer_plan(("address", "undefined"))
NOT_CLAIMED_BY_WP = "-fno-sanitize=alignment,function,nonnull-attribute,pointer-overflow,returns-nonnull-attribute"
LIMITS_OF_THE_MACHINE = frozenset({"stack-overflow", "out-of-memory", "allocation-size-too-big", RSS_LIMIT_RULE})
REFUSED_TEXT_RE = re.compile(r"(?:User Error|Failure):\s*(.*)")
PLACED_CLAUSE_RE = re.compile(r"((.*?):\d+) (.*)")


@dataclass(frozen=True)
class Disagreement:
    file: str | None
    what: str
    place: str = ""
    clause: str = ""


def runtime_text(name: str) -> str:
    return (leanc_runtime_dir() / name).read_text(encoding="utf-8")


def _with_terms_e_acsl_reads(text: str, terms: str) -> str:
    for annotation in reversed(find_annotations(text)):
        read = re.sub(rf"(?:\\|\b(?=valid_))({terms})(?= *\()", r"leanc_\1", text[annotation.start : annotation.end])
        text = text[: annotation.start] + NEGATIVE_REAL_RE.sub(r"\1(0 - \2)", read) + text[annotation.end :]
    return text


def _problem(tool: str, proc: ProcResult) -> str | None:
    if proc.ok:
        return None
    messages = REFUSED_TEXT_RE.findall(proc.stdout) or (proc.stderr or proc.stdout).strip().splitlines()[-1:] or ["no message"]
    return proc.error or (EXPIRED if proc.timed_out else f"{tool} failed: {messages[0]}")


def build_with_e_acsl(
    gate: WpGate, work: Path, limits: Limits, sources: Sequence[str], checks: Sequence[Path], functions: str = "", flags: str = ""
) -> str | None:
    spec, project = gate.spec, work / "project"
    shutil.copytree(gate.snapshot, project, dirs_exist_ok=True)
    texts = {
        project / rel: (gate.snapshot / rel).read_text(encoding="utf-8", errors="replace")
        for rel in (*spec.sources.headers, *spec.sources.editable)
    }
    names = TERMS if any(map(FLOATING_RE.search, texts.values())) else f"{TERMS}|{TERMS_FOR_INTEGERS}"
    for path, text in texts.items():
        path.write_text(_with_terms_e_acsl_reads(text, names), encoding="utf-8")
    terms = work / "terms.h"
    terms.write_text(WORDS_E_ACSL_LACKS, encoding="utf-8")
    includes = [f"-I{directory}" for directory in spec.sources.include_dirs]
    language = " ".join([f"-std={spec.language.standard}", *includes, *preprocessor_define_args(spec.compile.defines)])
    generated = work / f"{CHECKED}.c"
    reads = f"-no-unicode {KEEPS_BEHAVIORS_ABOUT_NAN} {ENDS_ON_BOOLEAN_CELLS} {ENUM_TYPES_FLAG} {gate.enum_types} -e-acsl-functions={functions}"
    instrument = [
        "--no-compile", "--no-assert-print-data", KEEPS_ARRAY_READS, f"--frama-c-extra={reads}", f"--extra-cpp-args={language} -include {terms}",
        f"--ocode={generated}", *spec.sources.editable, *sources,
    ]
    proc = gate.invoke(f"{work.name}-instrument", E_ACSL_COMPILER, [E_ACSL_COMPILER, "--quiet", *instrument], limits, cwd=project)
    if not proc.ok:
        return _problem(E_ACSL_COMPILER, proc)
    generated.write_text(with_exact_arithmetic(generated.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
    build = [
        "--compile-only", f"--cpp-flags={language} {STOPS_AT_AN_OVERFLOW} {WARNS_ABOUT_SIGNS} {flags}",
        f"--external-assert={' '.join(map(str, checks))}", f"--oexec-e-acsl={work / CHECKED}", str(generated),
    ]
    return _problem(E_ACSL_COMPILER, gate.invoke(f"{work.name}-build", E_ACSL_COMPILER, [E_ACSL_COMPILER, "--quiet", *build], limits, cwd=project))


def is_certain(gate: WpGate, work: Path, found: Disagreement) -> bool:
    code = (work / f"{CHECKED}.c").read_text(encoding="utf-8")
    warnings = {int(number) for number in WARNING_RE.findall((gate.raw_root / f"{work.name}-build.log").read_text(encoding="utf-8"))}
    file, _, line = found.place.rpartition(":")
    return not may_be_misread(code, warnings, [found.clause, *(check[0] for check in _requires_checked(code, gate.target))], file, line)


def build_with_sanitizers(gate: WpGate, work: Path, limits: Limits, sources: Sequence[str]) -> str | None:
    argv = [
        str(gate.ctx.tools.clang), *instrumented_compile_flags(gate.ctx, PLAN), NOT_CLAIMED_BY_WP, "-O0", "-w", "-Wno-error",
        *gate.spec.sources.editable, *sources, "-lm", "-o", str(work / SANITIZED),
    ]
    return _problem("clang", gate.invoke(f"{work.name}-sanitizer-build", "clang", argv, limits))


def run_program(
    gate: WpGate, program: Path, step: str, arguments: Sequence[str], timeout_s: float, max_output_bytes: int = MIB, stdin: str | None = None
) -> ProcResult:
    ctx = gate.ctx
    cwd = program.parent / f"files-{step}"
    cwd.mkdir()
    symbolizer = find_llvm_symbolizer(str(ctx.tools.clang), ctx.tools.clang_version, sandbox_active=ctx.sandbox.active)
    proc = ctx.run(
        [str(program), *arguments],
        limits=Limits(timeout_s=timeout_s, max_output_bytes=max_output_bytes),
        cwd=cwd,
        env_extra=sanitizer_env(PLAN, gate.spec.tests.memory_mb, symbolizer),
        stdin_data=None if stdin is None else stdin.encode("utf-8"),
        mounts=SandboxMounts(ro=[str(program.parent)], rw=[str(cwd)]),
    )
    gate.record(step, E_ACSL_TEST if program.name == CHECKED else SANITIZED, proc, max_output_bytes)
    return proc


def proved_but_false(reported: str) -> Disagreement:
    place, file, clause = PLACED_CLAUSE_RE.fullmatch(reported).groups()
    return Disagreement(file, f"makes the proved clause at {place} false, which E-ACSL reads as `{clause}`", place, clause)


def sanitizer_report(gate: WpGate, proc: ProcResult, inside: str | None = None) -> Disagreement | None:
    files = {*gate.spec.protected_paths(), *gate.spec.sources.editable}
    findings = parse_sanitizer_findings(proc.stderr, project_files=files, base_dir=str(gate.snapshot))
    if not findings or findings[0].diagnostic.rule_id in LIMITS_OF_THE_MACHINE:
        return None
    if inside is not None and all(frame.function != inside for frame in findings[0].frames):
        return None
    report = findings[0].diagnostic
    place = report.location
    return Disagreement(place and place.file, f"stops with `{report.message}`" + (f" at {place.short()}" if place else ""))


def _written(contracts: list[TargetContract], clause: str) -> int:
    return sum(len(re.findall(rf"\b{clause}\b", found.body)) for contract in contracts for found in find_annotations(contract.text))


def clauses_written(gate: WpGate, seen_by_frama_c: dict[str, str], clause: str) -> int:
    views = [gate.headers, *({unit: text} for unit, text in seen_by_frama_c.items())]
    return max(_written(target_contracts(gate.target, view), clause) for view in views)


def _requires_checked(code: str, target: str) -> set[tuple[str, str, str]]:
    return set(re.findall(CHECK_RE.format(function=re.escape(target)), code))


def requires_clauses(gate: WpGate, work: Path, seen_by_frama_c: dict[str, str]) -> tuple[int, int]:
    text = (work / f"{CHECKED}.c").read_text(encoding="utf-8", errors="replace")
    contract = target_contracts(f"{GENERATED_PREFIX}{gate.target}", {CHECKED: text})[:1]
    return len(_requires_checked(text, gate.target)), max(_written(contract, "requires"), clauses_written(gate, seen_by_frama_c, "requires"))
