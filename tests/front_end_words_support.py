from __future__ import annotations

import re
import subprocess
from functools import cache
from pathlib import Path

from record_layout_support import (
    HARNESS as TALLY_HARNESS,
    HARNESS_FILE,
    HEADER_FILE,
    PLAIN_HEADER,
    SAFE_INDEX,
    SIGNATURE,
    SOURCE_FILE,
    layout_project,
    tally_source,
)

from leanc.toolchain.context import BackendContext
from leanc.toolchain.tools import find_cbmc, find_clang

TOOL_TIMEOUT_S = 120
STANDARD = "-std=gnu17"
CBMC_PROVED_EXIT = 0
CBMC_REFUTED_EXIT = 10
MODEL_GAP_REMARKS = ("is not declared", "no body for")
CLANG_LIBRARY_PATTERN = "libclang-cpp.so*"
_LIBRARY_WORD_RE = re.compile(rb"(?<![A-Za-z0-9_$])[A-Za-z_][A-Za-z0-9_]{1,60}(?![A-Za-z0-9_$])")
_TOKEN_RE = re.compile(r"^(?P<kind>\S+) '(?P<spelling>[A-Za-z_]\w*)'", re.MULTILINE)
_MACRO_RE = re.compile(r"^#define (\w+)", re.MULTILINE)
NOT_A_KEYWORD_TOKEN = "identifier"
PREPROCESSOR_WORDS = frozenset({"_Pragma", "defined"})
BUILTIN_PREFIX = "__builtin_"
_BUILTIN_TYPE_RE = re.compile(r"FunctionDecl .* implicit (?:used )?(__builtin_\w+) '([^']*)'")
KNOWN_ATTRIBUTE_MARK = "KNOWN_ATTRIBUTE"

HEADER = HEADER_FILE
EDITABLE = SOURCE_FILE
HARNESS = HARNESS_FILE
HARNESS_MAIN = "int main(void)"
HARNESS_BOUND = "count <= 4)"


def run_in(directory: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, cwd=directory, timeout=TOOL_TIMEOUT_S, check=False)


def clang_on(directory: Path, text: str, *options: str) -> subprocess.CompletedProcess[str]:
    (directory / "probe.c").write_text(text, encoding="utf-8")
    return run_in(directory, [str(find_clang()), STANDARD, "-w", "-ferror-limit=0", *options, "probe.c"])


@cache
def clang_library_words() -> frozenset[str]:
    clang = Path(str(find_clang())).resolve()
    libraries = sorted((clang.parent.parent / "lib").glob(CLANG_LIBRARY_PATTERN))
    binary = libraries[0] if libraries else clang
    return frozenset(word.decode() for word in _LIBRARY_WORD_RE.findall(binary.read_bytes()))


def clang_keywords(directory: Path) -> frozenset[str]:
    macros = set(_MACRO_RE.findall(clang_on(directory, "", "-dM", "-E").stdout))
    words = sorted(clang_library_words() - macros - PREPROCESSOR_WORDS)
    dumped = clang_on(directory, "\n".join(words) + "\n", "-fsyntax-only", "-Xclang", "-dump-tokens").stderr
    return frozenset(
        token.group("spelling") for token in _TOKEN_RE.finditer(dumped) if token.group("kind") != NOT_A_KEYWORD_TOKEN
    ) & set(words)


def clang_attributes(directory: Path) -> list[str]:
    macros = set(_MACRO_RE.findall(clang_on(directory, "", "-dM", "-E").stdout))
    asked = "".join(
        f"#if __has_attribute({word})\n{KNOWN_ATTRIBUTE_MARK} {word}\n#endif\n"
        for word in sorted(clang_library_words() - macros - PREPROCESSOR_WORDS)
        if not word.startswith("__")
    )
    lines = clang_on(directory, asked, "-E", "-P").stdout.splitlines()
    return [line.split()[1] for line in lines if line.startswith(KNOWN_ATTRIBUTE_MARK)]


def clang_builtin_types(directory: Path) -> dict[str, str]:
    names = sorted(word for word in clang_library_words() if word.startswith(BUILTIN_PREFIX))
    calls = "".join(f"void f{index}(void) {{ {name}(); }}\n" for index, name in enumerate(names))
    return dict(_BUILTIN_TYPE_RE.findall(clang_on(directory, calls, "-fsyntax-only", "-Xclang", "-ast-dump").stdout))


def native_value(directory: Path, program: str, *options: str, compiler: str | None = None) -> int:
    main = '#include <stdio.h>\nint main(void)\n{\n    return printf("%ld", probe()) < 0;\n}\n'
    (directory / "native.c").write_text(program + main, encoding="utf-8")
    argv = [compiler or str(find_clang()), STANDARD, "-w", *options, "-o", "probe", "native.c"]
    built = run_in(directory, argv)
    assert built.returncode == 0, built.stderr
    return int(run_in(directory, [str(directory / "probe")]).stdout)


def clang_accepts(directory: Path, program: str) -> bool:
    return clang_on(directory, program, "-fsyntax-only").returncode == 0


def _cbmc_exit(directory: Path, program: str, value: int) -> int | None:
    main = f'int main(void)\n{{\n    __CPROVER_assert(probe() == {value}, "native value");\n    return 0;\n}}\n'
    (directory / "model.c").write_text(program + main, encoding="utf-8")
    checked = run_in(directory, [str(find_cbmc()), "model.c"])
    remarks = checked.stdout + checked.stderr
    return None if any(remark in remarks for remark in MODEL_GAP_REMARKS) else checked.returncode


def cbmc_refutes(directory: Path, program: str, value: int) -> bool:
    return _cbmc_exit(directory, program, value) == CBMC_REFUTED_EXIT


def cbmc_agrees(directory: Path, program: str, *options: str) -> bool:
    return _cbmc_exit(directory, program, native_value(directory, program, *options)) == CBMC_PROVED_EXIT


def cbmc_disagrees(directory: Path, program: str, *options: str) -> bool:
    return cbmc_refutes(directory, program, native_value(directory, program, *options))


def window_context(
    tmp_path: Path, *, header: str = "", source: str = "", index: str = SAFE_INDEX, harness: str = "", bound: str = "4"
) -> BackendContext:
    return layout_project(
        tmp_path,
        source=tally_source(source, index),
        header=PLAIN_HEADER.replace(SIGNATURE, header + SIGNATURE),
        harness=TALLY_HARNESS.replace(HARNESS_MAIN, harness + HARNESS_MAIN).replace(HARNESS_BOUND, f"count <= {bound})"),
    )
