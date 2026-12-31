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
from leanc.backends.wp.gate_state import WpGate
from leanc.foundation.runner import MIB, Limits, ProcResult
from leanc.foundation.sandbox import SandboxMounts
from leanc.rules.acsl import TargetContract, find_annotations, target_contracts
from leanc.toolchain.context import leanc_runtime_dir

E_ACSL_COMPILER = "e-acsl-gcc"
E_ACSL_TEST = "e-acsl-test"
GENERATED_PREFIX = "__gen_e_acsl_"
CHECKED, SANITIZED = "checked", "sanitized"
EXPIRED = "the time for this check was used up"
KEEPS_ARRAY_READS = "--no-constfold"
SHIFTS_ROUND_DOWN = "-D__gmpz_tdiv_q_2exp=__gmpz_fdiv_q_2exp"
STOPS_AT_AN_OVERFLOW = "-fsanitize=signed-integer-overflow -fsanitize-undefined-trap-on-error"
WARNS_ABOUT_SIGNS = "-Wsign-compare -Wsign-conversion"
SIGN_WARNING_RE = re.compile(rf"/{CHECKED}\.c:(\d+):\d+: warning: .*sign")
END_OF_A_FUNCTION_RE = re.compile(r"^(?=})", re.MULTILINE)
EVALUATES_A_CONTRACT_RE = re.compile(rf"^\w[^;{{}}]*\b{GENERATED_PREFIX}\w+\([^;]*\)\n{{", re.MULTILINE)
STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')
PART_OF_E_ACSL = "__e_acsl_", GENERATED_PREFIX
EXACT_RE = re.compile(rf"(?:__e_acsl_assert_register_|__gmp[zq]_)\w*\(.*|{GENERATED_PREFIX}size\w* = .*", re.DOTALL)
NARROW, WIDENING = r"[\w)] (?:[/%&|^]|>>) |~", r"[\w)] (?:[-+*]|<<) "
DOUBTFUL_ARITHMETIC_RE = re.compile(rf"\(unsigned (?:int|long|long long)\)|(?:{NARROW}).*{WIDENING}|{WIDENING}.*(?:{NARROW})", re.DOTALL)
DOUBTFUL_ANNOTATION_RE = re.compile(
    r"\\exists\b[^;]*;[^;]*&&[^;]*&&|\b(?:assumes|predicate|logic)\b.*(?:\((?:float|double)\)\s*[(\d.]|[\d.]f\b)", re.DOTALL
)
KEEPS_BEHAVIORS_ABOUT_NAN = "-warn-special-float none"
ENDS_ON_BOOLEAN_CELLS = "-no-warn-invalid-bool"
TERMS = "is_finite|is_NaN|valid_string|valid_read_string"
TERMS_FOR_INTEGERS = "min|max|abs"
FLOATING_RE = re.compile(r"\b(?:float|double|real)\b")
NEGATIVE_REAL_RE = re.compile(r"((?:[(,=<>&|?:!{]|\b(?:requires|ensures|assumes|invariant|assert)\b)\s*)-\s*(\d+\.\d*(?:[eE][-+]?\d+)?)")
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
CLAIMED_BY_WP_TOO = "-fsanitize=float-cast-overflow"
NOT_CLAIMED_BY_WP = "-fno-sanitize=alignment,function,nonnull-attribute,pointer-overflow,returns-nonnull-attribute"
LIMITS_OF_THE_MACHINE = frozenset({"stack-overflow", "out-of-memory", "allocation-size-too-big", RSS_LIMIT_RULE})
REFUSED_TEXT_RE = re.compile(r"(?:User Error|Failure):\s*(.*)")
PLACED_CLAUSE_RE = re.compile(r"((.*?):\d+) (.*)")


@dataclass(frozen=True)
class Disagreement:
    file: str | None
    what: str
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
    argv = [
        E_ACSL_COMPILER, "--compile", "--quiet", "--instrumented-only", KEEPS_ARRAY_READS,
        f"--frama-c-extra=-no-unicode {KEEPS_BEHAVIORS_ABOUT_NAN} {ENDS_ON_BOOLEAN_CELLS} {ENUM_TYPES_FLAG} {gate.enum_types} -e-acsl-functions={functions}",
        f"--extra-cpp-args={language} -include {terms}", f"--cpp-flags={language} {SHIFTS_ROUND_DOWN} {STOPS_AT_AN_OVERFLOW} {WARNS_ABOUT_SIGNS} {flags}",
        f"--external-assert={' '.join(map(str, checks))}", f"--ocode={work / CHECKED}.c", f"--oexec-e-acsl={work / CHECKED}",
        *spec.sources.editable, *sources,
    ]
    return _problem(E_ACSL_COMPILER, gate.invoke(f"{work.name}-build", E_ACSL_COMPILER, argv, limits, cwd=project))


def doubtful_arithmetic(text: str, build_log: str, clause: str) -> bool:
    warned = {int(line) for line in SIGN_WARNING_RE.findall(build_log)}
    file, _, line = clause.rpartition(":")
    number = 1
    for function in END_OF_A_FUNCTION_RE.split(text):
        holds_the_clause = bool(file) and f'.file = "{file}";' in function and f".line = {line};" in function
        is_read = holds_the_clause or EVALUATES_A_CONTRACT_RE.search(function) is not None
        for statement in STRING_RE.sub("", function).split(";"):
            lines = range(number, number + statement.count("\n") + 1)
            number = lines[-1]
            if is_read and any(part in statement for part in PART_OF_E_ACSL):
                if warned.intersection(lines) or DOUBTFUL_ARITHMETIC_RE.search(EXACT_RE.sub("", statement)):
                    return True
    return False


def is_certain(gate: WpGate, work: Path, found: Disagreement) -> bool:
    texts = [*gate.headers.values(), *((gate.snapshot / rel).read_text(encoding="utf-8", errors="replace") for rel in gate.spec.sources.editable)]
    if any(DOUBTFUL_ANNOTATION_RE.search(annotation.body) for text in texts for annotation in find_annotations(text)):
        return False
    generated = (work / f"{CHECKED}.c").read_text(encoding="utf-8", errors="replace")
    return not doubtful_arithmetic(generated, (gate.raw_root / f"{work.name}-build.log").read_text(encoding="utf-8"), found.clause)


def build_with_sanitizers(gate: WpGate, work: Path, limits: Limits, sources: Sequence[str]) -> str | None:
    argv = [
        str(gate.ctx.tools.clang), *instrumented_compile_flags(gate.ctx, PLAN), CLAIMED_BY_WP_TOO, NOT_CLAIMED_BY_WP, "-O0", "-w", "-Wno-error",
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
    return Disagreement(file, f"makes the proved clause at {place} false, which E-ACSL reads as `{clause}`", place)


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


def requires_clauses(gate: WpGate, work: Path, seen_by_frama_c: dict[str, str]) -> tuple[int, int]:
    text = (work / f"{CHECKED}.c").read_text(encoding="utf-8", errors="replace")
    checks = re.findall(CHECK_RE.format(function=re.escape(gate.target)), text)
    contract = target_contracts(f"{GENERATED_PREFIX}{gate.target}", {CHECKED: text})[:1]
    return len(set(checks)), max(_written(contract, "requires"), clauses_written(gate, seen_by_frama_c, "requires"))
