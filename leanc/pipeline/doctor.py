from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from leanc.backends.cbmc.compile_flags import (
    cbmc_host_profile,
    cbmc_preprocessor_macro_args,
    normalize_host_architecture,
    normalize_host_system,
)
from leanc.backends.cbmc.second_solver import EXTERNAL_SOLVER_FLAG, answered_in_full
from leanc.backends.object_tools import (
    NM_CANDIDATES,
    ObjectFormat,
    find_section_tools,
    first_tool,
    missing_section_tool_message,
    object_format,
)
from leanc.backends.wp.corrections import compiler_argv, write_source
from leanc.backends.wp.installation import tool_path
from leanc.foundation.redact import redact
from leanc.foundation.runner import Limits, ProcResult, minimal_env, run_command
from leanc.foundation.sandbox import (
    NetworkIsolation,
    Sandbox,
    SandboxMounts,
    detect_sandbox,
    network_probe_blocked,
)
from leanc.rules.predefined_macros import PREDEFINED_MACRO_DUMP_ARGS, parse_predefined_macros
from leanc.specs.approval import leanc_home
from leanc.specs.model import CompileConfig
from leanc.toolchain.cadical import (
    CADICAL,
    CADICAL_ENV,
    MEASURED_CADICAL,
    cadical_candidates,
    cadical_directories,
    cadical_problem,
    find_cadical,
)
from leanc.toolchain.cprover import (
    TESTED_INDUCTIVE_CBMC,
    CproverPin,
    ToolRelease,
    cprover_pin,
    pinned_releases_text,
    unmeasured_bounded_release,
)
from leanc.toolchain.cxx import find_clangxx
from leanc.toolchain.dwarfdump import DWARFDUMP_ENV, DWARFDUMP_NAME, dwarfdump_problem, find_llvm_dwarfdump
from leanc.toolchain.environment import toolchain
from leanc.toolchain.framac import INSTALL_HINT as WP_HINT
from leanc.toolchain.framac import MIN_FRAMAC_MAJOR, FramaC, find_framac, framac_version_key, unmeasured_framac_release
from leanc.toolchain.lean import INSTALL_HINT as LEAN_HINT
from leanc.toolchain.lean import find_lean
from leanc.toolchain.tools import GOTO_CC_ENV, GOTO_INSTRUMENT_ENV, find_cbmc, find_clang, find_tool, tool_version

APT_HINT = "sudo apt-get install -y clang-18 libclang-rt-18-dev llvm-18 cbmc gcc bubblewrap   (Ubuntu 24.04 / Debian)"
BREW_HINT = "brew install llvm cbmc   (macOS; Xcode Command Line Tools provide clang/nm/otool)"
WINDOWS_HINT = "winget install LLVM.LLVM   (plus CBMC and MinGW-w64 gcc for the CBMC preprocessor)"
GCC = "gcc"
GCC_PURPOSE = "CBMC, Frama-C and the integrity gate's predefined-macro check preprocess with gcc"
MIN_PYTHON = (3, 11)
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"

ANALYZER_PROBE_C = "int f(int *p){ if(!p) return *p; return 0; }\n"
SANITIZER_PROBE_C = (
    "#include <stdlib.h>\nint main(int c,char**v){int *p=malloc(4*sizeof(int)); int r=p[c]; free(p); return r*0;}\n"
)
CBMC_PROBE_C = (
    "#include <assert.h>\nint nondet_int(void);\nint main(void){int x=nondet_int(); if(x>0 && x<10) assert(x*2<20); "
    "return 0;}\n"
)
INTEGRITY_PROBE_C = "int leanc_doctor_probe(void) { return 0; }\n"
INTEGRITY_PROBE_TIMEOUT_S = 60
ANALYZER_TIMEOUT_S = 60
SANITIZER_BUILD_TIMEOUT_S = 120
SANITIZER_RUN_TIMEOUT_S = 30
CBMC_TIMEOUT_S = 120
CORRECTIONS_TIMEOUT_S = 120
SHOWN_STDERR_CHARS = 300
SHOWN_RUN_STDERR_CHARS = 200
CBMC_SUCCESS_MARKERS = ('"cProverStatus": "success"', '"cProverStatus":"success"')
INDUCTIVE_GATE_SUFFIX = " (inductive gate)"
FRAMAC_ROW = "frama-c-wp (wp gate)"
CPROVER_PIN_CHECK = "cbmc release pin" + INDUCTIVE_GATE_SUFFIX
CADICAL_ROW = f"{CADICAL} (cbmc and inductive gates)"
CADICAL_HINT = (
    "optional: it takes turns with the SAT solver of CBMC where that one is slow; without it the run ends at the time limit; Lean 4.35.0 "
    f"ships it, or install CaDiCaL {' or '.join(MEASURED_CADICAL)} or set {CADICAL_ENV}"
)


def _install_hint() -> str:
    if sys.platform == "darwin":
        return BREW_HINT
    if sys.platform == "win32":
        return WINDOWS_HINT
    return APT_HINT


def _sanitizer_fix_hint() -> str:
    if sys.platform == "darwin":
        return "install Xcode Command Line Tools or Homebrew llvm for sanitizer runtimes"
    if sys.platform == "win32":
        return "install LLVM for Windows with compiler-rt sanitizer runtimes"
    return "install the sanitizer runtime, e.g. libclang-rt-18-dev"


def _default_object_format() -> ObjectFormat:
    if sys.platform == "darwin":
        return "macho"
    if sys.platform == "win32":
        return "coff"
    return "elf"


@dataclass
class Check:
    name: str
    ok: bool
    required: bool
    detail: str
    fix: str = ""


def _tiny_c(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


def _safe_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.port:
            host += f":{parts.port}"
    except ValueError:
        return "[unparsable URL]"
    return redact(urlunsplit((parts.scheme, host, parts.path, "", "")))


def _python_check() -> Check:
    ok = sys.version_info >= MIN_PYTHON
    return Check("python", ok, True, sys.version.split()[0], "" if ok else "Python 3.11+ is required")


def _missing_clang_checks() -> list[Check]:
    hint = (
        f"LEANC_CLANG={os.environ['LEANC_CLANG']!r} is not an executable"
        if os.environ.get("LEANC_CLANG")
        else f"install clang ({_install_hint()}) or set LEANC_CLANG"
    )
    return [
        Check("clang", False, True, "not found", hint),
        Check("clang-static-analyzer", False, True, "not checked: clang missing", hint),
        Check("sanitizers", False, True, "not checked: clang missing", hint),
    ]


def _sarif_finding_count(sarif: Path) -> int:
    return len(json.loads(sarif.read_text())["runs"][0]["results"])


def _static_analyzer_check(clang: str, workdir: Path) -> Check:
    src = _tiny_c(workdir, "sa.c", ANALYZER_PROBE_C)
    sarif = workdir / "sa.sarif"
    result = run_command(
        [clang, "--analyze", "--analyzer-output", "sarif", "-o", str(sarif), str(src)],
        cwd=workdir,
        limits=Limits(timeout_s=ANALYZER_TIMEOUT_S),
        env=minimal_env(),
    )
    ok = False
    detail = result.error or result.stderr.strip()[-SHOWN_STDERR_CHARS:]
    if sarif.exists():
        try:
            findings = _sarif_finding_count(sarif)
        except (ValueError, KeyError, IndexError) as exc:
            detail = f"SARIF unparsable: {exc}"
        else:
            ok = findings >= 1
            detail = f"SARIF output ok ({findings} finding(s) on probe file)"
    return Check("clang-static-analyzer", ok, True, detail, "" if ok else "clang --analyze with SARIF output must work")


def _sandboxed_sanitizer_run(exe: Path, workdir: Path, sandbox: Sandbox) -> tuple[bool, str]:
    run = run_command(
        [str(exe)],
        cwd=workdir,
        limits=Limits(timeout_s=SANITIZER_RUN_TIMEOUT_S),
        env=minimal_env({"ASAN_OPTIONS": "detect_leaks=1"}),
        sandbox=sandbox,
        mounts=SandboxMounts(ro=[str(workdir)]),
    )
    if run.exit_code == 0:
        return True, "; sandboxed run ok"
    return False, f"; sandboxed run exit {run.exit_code}: {run.stderr.strip()[-SHOWN_RUN_STDERR_CHARS:]}"


def _sanitizer_check(clang: str, workdir: Path, sandbox: Sandbox) -> Check:
    src = _tiny_c(workdir, "san.c", SANITIZER_PROBE_C)
    exe = workdir / ("san.exe" if sys.platform == "win32" else "san")
    build = run_command(
        [clang, "-g", "-fsanitize=address,undefined", str(src), "-o", str(exe)],
        cwd=workdir,
        limits=Limits(timeout_s=SANITIZER_BUILD_TIMEOUT_S),
        env=minimal_env(),
    )
    fix_hint = _sanitizer_fix_hint()
    if not (build.ok and exe.exists()):
        return Check(
            "sanitizers",
            False,
            True,
            (build.error or build.stderr.strip())[-SHOWN_STDERR_CHARS:],
            fix_hint,
        )
    if sandbox.active:
        ok, run_detail = _sandboxed_sanitizer_run(exe, workdir, sandbox)
    else:
        ok, run_detail = True, "; run skipped (no sandbox)"
    return Check("sanitizers", ok, True, "ASan+UBSan build ok" + run_detail, "" if ok else fix_hint)


def _gcc_check() -> Check:
    profile = cbmc_host_profile()
    required = profile is None or profile.preprocessor == GCC
    gcc = find_tool(GCC)
    if not gcc:
        detail = "not found" if required else "not found (optional on macOS: CBMC preprocesses with clang; needed for wp)"
        return Check(GCC, False, required, detail, f"install gcc ({_install_hint()}); {GCC_PURPOSE}")
    return Check(GCC, True, required, f"{gcc}: {tool_version(gcc)}")


def _warning(problem: str | None) -> str:
    return f"; warning: {problem}" if problem else ""


def _cbmc_probe(cbmc: str, workdir: Path, *args: str, sandbox: Sandbox | None = None, mounts: SandboxMounts | None = None) -> ProcResult:
    src = _tiny_c(workdir, "cb.c", CBMC_PROBE_C)
    return run_command(
        [cbmc, str(src), "--signed-overflow-check", "--json-ui", *args],
        cwd=workdir,
        limits=Limits(timeout_s=CBMC_TIMEOUT_S),
        env=minimal_env(),
        sandbox=sandbox,
        mounts=mounts,
    )


def _cbmc_check(cbmc: str | None, workdir: Path) -> Check:
    if not cbmc:
        return Check("cbmc", False, True, "not found", f"install CBMC ({_install_hint()}) or set LEANC_CBMC")
    result = _cbmc_probe(cbmc, workdir)
    ok = any(marker in result.stdout for marker in CBMC_SUCCESS_MARKERS)
    version = tool_version(cbmc)
    return Check(
        "cbmc",
        ok,
        True,
        f"{cbmc}: {version}"
        + _warning(unmeasured_bounded_release(version))
        + ("" if ok else f"; probe failed: {(result.error or result.stderr)[-SHOWN_RUN_STDERR_CHARS:]}"),
        "" if ok else "CBMC needs a working C preprocessor (gcc or clang on PATH)",
    )


def _probe_object_format(clang: str | None, workdir: Path) -> ObjectFormat:
    if not clang:
        return _default_object_format()
    src = _tiny_c(workdir, "integrity_probe.c", INTEGRITY_PROBE_C)
    obj = workdir / "integrity_probe.o"
    compiled = run_command(
        [clang, "-c", str(src), "-o", str(obj)],
        cwd=workdir,
        limits=Limits(timeout_s=INTEGRITY_PROBE_TIMEOUT_S),
        env=minimal_env(),
    )
    if compiled.ok and obj.is_file():
        return object_format(str(obj))
    return _default_object_format()


def _integrity_check(clang: str | None, workdir: Path) -> Check:
    problems: list[str] = []
    nm = first_tool(NM_CANDIDATES, find_tool)
    if not nm:
        problems.append("nm / llvm-nm not found")
    fmt = _probe_object_format(clang, workdir)
    section_tool = find_section_tools(find_tool).select(fmt)
    if section_tool is None:
        problems.append(missing_section_tool_message(fmt))
    profile = cbmc_host_profile()
    mirror_detail = ""
    if profile is None:
        problems.append(
            f"unsupported CBMC host platform/architecture: {normalize_host_system()}/{normalize_host_architecture()}"
        )
    else:
        preproc = clang if profile.preprocessor == "clang" else find_tool(GCC)
        if not preproc:
            problems.append(f"{profile.preprocessor} not found for CBMC predefined-macro mirror")
        else:
            argv = [preproc, *cbmc_preprocessor_macro_args(CompileConfig(), "c17"), *PREDEFINED_MACRO_DUMP_ARGS]
            probe = run_command(
                argv, cwd=workdir, limits=Limits(timeout_s=INTEGRITY_PROBE_TIMEOUT_S), env=minimal_env()
            )
            parsed = parse_predefined_macros(probe.stdout) if probe.ok else None
            if not probe.ok or parsed is None or parsed.unparsed or not parsed.definitions:
                reason = probe.error or probe.stderr.strip()[-SHOWN_RUN_STDERR_CHARS:] or f"exit {probe.exit_code}"
                problems.append(f"CBMC macro mirror failed ({profile.system}/{profile.architecture}): {reason}")
            else:
                mirror_detail = f"; CBMC macro mirror ok ({profile.system}/{profile.architecture} via {profile.preprocessor})"
    if problems:
        return Check("integrity", False, True, "; ".join(problems), f"install binutils/LLVM tools and compiler ({_install_hint()})")
    return Check("integrity", True, True, f"nm + {section_tool.name} ({fmt}){mirror_detail}")


def _network_note(network: NetworkIsolation) -> str:
    return f"; network: {network.value}"


def _sandbox_check(sandbox_preference: str, sandbox: Sandbox, workdir: Path) -> Check:
    if sandbox_preference == "none":
        return Check("sandbox", True, False, "skipped (--no-sandbox); untrusted tests would be SKIPPED")
    if sandbox.active:
        network = network_probe_blocked(sandbox, workdir)
        blocked = network is NetworkIsolation.BLOCKED
        return Check(
            "sandbox",
            blocked,
            True,
            sandbox.note + _network_note(network),
            "" if blocked else "bwrap must isolate the network",
        )
    fix = (
        "install bubblewrap and enable unprivileged user namespaces; without it Lean C refuses to execute "
        "untrusted test programs (static analysis and CBMC still run)"
        if sys.platform.startswith("linux")
        else "Linux bubblewrap sandboxing is unavailable on this OS; use a Linux container/VM for sandboxed dynamic "
        "tests, or pass --no-sandbox (sanitizer tests stay SKIPPED and verdict stays UNKNOWN)"
    )
    return Check("sandbox", False, True, sandbox.note, fix)


def _toolchain_checks(clang: str | None, cbmc: str | None, sandbox: Sandbox, sandbox_preference: str) -> list[Check]:
    checks: list[Check] = []
    with tempfile.TemporaryDirectory(prefix="leanc-doctor-") as temporary:
        workdir = Path(temporary)
        if clang:
            checks.append(Check("clang", True, True, f"{clang}: {tool_version(clang)}"))
            checks.append(_static_analyzer_check(clang, workdir))
            checks.append(_sanitizer_check(clang, workdir, sandbox))
        else:
            checks.extend(_missing_clang_checks())
        checks.append(_gcc_check())
        checks.append(_cbmc_check(cbmc, workdir))
        checks.append(_cadical_check(cbmc, workdir, sandbox))
        checks.append(_integrity_check(clang, workdir))
        checks.append(_sandbox_check(sandbox_preference, sandbox, workdir))
    return checks


def _llm_provider_check() -> Check:
    key = bool(os.environ.get("LEANC_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    model = os.environ.get("LEANC_MODEL")
    base = _safe_url(os.environ.get("LEANC_BASE_URL", DEFAULT_OPENAI_BASE_URL))
    custom_base = bool(os.environ.get("LEANC_BASE_URL"))
    configured = bool(model and (key or custom_base))
    if configured:
        detail = f"OpenAI-compatible provider configured (model {model}, base {base}{'' if key else ', no API key'})"
    elif key:
        detail = "API key present but LEANC_MODEL not set"
    else:
        detail = "no API key: offline mode (verification works; use --provider mock for generation/repair demos)"
    return Check(
        "llm-provider", configured, False, detail, "" if configured else "set LEANC_API_KEY and LEANC_MODEL (optional)"
    )


def _clangxx_check(clang: str | None) -> Check:
    cxx = find_clangxx(clang)
    return Check(
        "clang++ (C++20 specs)",
        bool(cxx),
        False,
        f"{cxx}: {tool_version(cxx)}" if cxx else "not found",
        "" if cxx else "install clang++ (same version as clang) or set LEANC_CLANGXX",
    )


def _dwarfdump_check(clang: str | None) -> Check:
    clang_version = tool_version(clang) if clang else None
    dwarfdump = find_llvm_dwarfdump(clang, clang_version)
    version = tool_version(dwarfdump) if dwarfdump else None
    problem = dwarfdump_problem(dwarfdump, version, clang_version)
    return Check(
        f"{DWARFDUMP_NAME} (cbmc gate)",
        problem is None,
        True,
        f"{dwarfdump}: {version}" if problem is None else problem,
        "" if problem is None else f"install the LLVM tools of the compiler's release ({_install_hint()}) or set {DWARFDUMP_ENV}",
    )


def _cadical_check(cbmc: str | None, workdir: Path, sandbox: Sandbox) -> Check:
    cadical = find_cadical()
    if cadical is None:
        problems = [problem for path in cadical_candidates() if (problem := cadical_problem(path))]
        return Check(CADICAL_ROW, False, False, "not used: " + ("; ".join(problems) or "not found"), CADICAL_HINT)
    detail = f"{cadical}: {tool_version(cadical)}"
    if cbmc:
        mounts = SandboxMounts(ro=[str(workdir), *cadical_directories(cadical)])
        probe = _cbmc_probe(cbmc, workdir, EXTERNAL_SOLVER_FLAG, cadical, sandbox=sandbox, mounts=mounts)
        if not answered_in_full(probe):
            reason = (probe.error or probe.stderr).strip()[-SHOWN_RUN_STDERR_CHARS:]
            return Check(CADICAL_ROW, False, False, f"{detail}; gives CBMC no answer: {reason}", CADICAL_HINT)
    return Check(CADICAL_ROW, True, False, detail)


def _corrections_problem(framac: FramaC) -> str | None:
    with tempfile.TemporaryDirectory(prefix="leanc-doctor-") as temporary:
        source = write_source(Path(temporary))
        build = run_command(
            compiler_argv(framac, source),
            cwd=source.parent,
            limits=Limits(timeout_s=CORRECTIONS_TIMEOUT_S),
            env=minimal_env({"PATH": tool_path(framac), "TMPDIR": temporary}),
        )
    if build.ok:
        return None
    return f"ocamlfind next to frama-c cannot compile Lean C's corrections of WP: {(build.error or build.stderr.strip())[-SHOWN_STDERR_CHARS:]}"


def _framac_check() -> Check:
    framac = find_framac()
    if not framac:
        return Check(FRAMAC_ROW, False, False, "not found", WP_HINT)
    version = tool_version(framac.frama_c)
    detail = f"{framac.frama_c}: {version}" + (f"; why3 {framac.why3}" if framac.why3 else "; why3 missing")
    if framac_version_key(version)[0] < MIN_FRAMAC_MAJOR:
        return Check(FRAMAC_ROW, False, False, f"{detail}; the wp gate needs Frama-C {MIN_FRAMAC_MAJOR} or newer", WP_HINT)
    problem = _corrections_problem(framac)
    detail += (f"; {problem}" if problem else "; corrections of WP ok") + _warning(unmeasured_framac_release(version))
    ok = bool(framac.why3) and problem is None
    return Check(FRAMAC_ROW, ok, False, detail, "" if ok else WP_HINT)


def _lean_check() -> Check:
    lean = find_lean()
    if not lean:
        return Check("lean (lean gate)", False, False, "not found", LEAN_HINT)
    ok = bool(lean.leanchecker)
    detail = f"{lean.lean}: {lean.version_line or lean.version}" + ("; leanchecker ok" if ok else "; leanchecker MISSING")
    detail += "; second kernel ok" if lean.has_second_kernel else "; no leanexport and con-ron: no second kernel re-checks proofs"
    return Check(
        "lean (lean gate)",
        ok,
        False,
        detail,
        "" if ok else "the lean gate requires leanchecker (ships with Lean 4 release toolchains)",
    )


def _cprover_install_hint(env_var: str) -> str:
    return f"install CBMC {' or '.join(TESTED_INDUCTIVE_CBMC)} (it ships goto-cc and goto-instrument) or set {env_var}"


def _cprover_tool_check(release: ToolRelease, env_var: str) -> Check:
    ok = release.problem is None
    detail = f"{release.path}: {release.version_line or '-'}; {release.status()}" if release.path else release.status()
    fix = "" if ok else _cprover_install_hint(env_var)
    return Check(release.tool.value + INDUCTIVE_GATE_SUFFIX, ok, False, detail, fix)


def _cprover_pin_check(pin: CproverPin) -> Check:
    fix = (
        ""
        if pin.tested
        else "the inductive gate gives ERROR unless cbmc, goto-cc and goto-instrument all report one tested release "
        f"({pinned_releases_text()})"
    )
    return Check(CPROVER_PIN_CHECK, pin.tested, False, pin.describe(), fix)


def inductive_tool_checks(pin: CproverPin) -> list[Check]:
    return [
        _cprover_tool_check(pin.goto_cc, GOTO_CC_ENV),
        _cprover_tool_check(pin.goto_instrument, GOTO_INSTRUMENT_ENV),
        _cprover_pin_check(pin),
    ]


def _approval_key_check() -> Check:
    key_path = leanc_home() / "approval.key"
    return Check(
        "approval-key",
        key_path.is_file(),
        False,
        f"{key_path} {'exists' if key_path.is_file() else 'will be created on first `leanc spec approve`'}",
    )


def run_doctor(sandbox_preference: str = "auto") -> list[Check]:
    checks = [_python_check()]
    clang = find_clang()
    cbmc = find_cbmc()
    sandbox = detect_sandbox(sandbox_preference)
    checks.extend(_toolchain_checks(clang, cbmc, sandbox, sandbox_preference))
    checks.append(_llm_provider_check())
    checks.append(_dwarfdump_check(clang))
    checks.append(_clangxx_check(clang))
    checks.append(_framac_check())
    checks.append(_lean_check())
    checks.extend(inductive_tool_checks(cprover_pin(toolchain())))
    checks.append(_approval_key_check())
    return checks


def checks_to_json(checks: list[Check]) -> list[dict]:
    return [asdict(c) for c in checks]
