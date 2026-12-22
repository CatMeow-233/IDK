from __future__ import annotations

import re
import subprocess
from functools import cache
from pathlib import Path

from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context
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

HEADER = "include/w.h"
EDITABLE = "src/w.c"
HARNESS = "harness/h.c"
HEADER_TEXT = "#ifndef W_H\n#define W_H\n#include <stddef.h>\n{extra}unsigned w_tally(const unsigned char *table, size_t count);\n#endif\n"
SOURCE_TEXT = (
    '#include "w.h"\n{before}'
    "unsigned w_tally(const unsigned char *table, size_t count)\n{{\n"
    "    unsigned char window[4] = {{0, 0, 0, 0}};\n    unsigned total = 0;\n"
    "    if (count > 4) {{\n        return 0;\n    }}\n"
    "    for (size_t i = 0; i < count; i++) {{\n        window[i] = table[i];\n    }}\n"
    "    if (count == 4 && table[0] == 0xA7) {{\n        window[{index}] = 0;\n    }}\n"
    "    for (size_t i = 0; i < count; i++) {{\n        total += window[i];\n    }}\n"
    "    return total;\n}}\n"
)
HARNESS_TEXT = (
    '#include <assert.h>\n#include <stddef.h>\n#include "leanc.h"\n#include "w.h"\n{before}'
    "int main(void)\n{{\n    unsigned char table[4];\n    size_t count = nondet_size_t();\n"
    "    LEANC_ASSUME(count <= {bound});\n"
    "    for (size_t i = 0; i < 4; i++) {{\n        table[i] = nondet_uchar();\n    }}\n"
    "    unsigned total = w_tally(table, count);\n"
    '    LEANC_REACH("called");\n    assert(total <= 4u * 255u);\n    return 0;\n}}\n'
)
CBMC_GATES = ("compile", "cbmc")
SAFE_INDEX = "3"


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


def window_spec(gates: tuple[str, ...] = CBMC_GATES) -> Spec:
    return Spec.model_validate(
        {
            "spec_id": "front-end-words",
            "version": 1,
            "title": "window tally",
            "requirement": "test",
            "target": {
                "function": "w_tally",
                "signature": "unsigned w_tally(const unsigned char *table, size_t count)",
                "returns": {"type": "unsigned"},
            },
            "sources": {"editable": [EDITABLE], "headers": [HEADER], "include_dirs": ["include"]},
            "verification": {"harness": HARNESS, "unwind": 6, "timeout_s": TOOL_TIMEOUT_S},
            "gates": list(gates),
        }
    )


def window_context(
    tmp_path: Path, *, header: str = "", source: str = "", index: str = SAFE_INDEX, harness: str = "", bound: str = "4"
) -> BackendContext:
    root = tmp_path / "proj"
    files = {
        HEADER: HEADER_TEXT.format(extra=header),
        EDITABLE: SOURCE_TEXT.format(before=source, index=index),
        HARNESS: HARNESS_TEXT.format(before=harness, bound=bound),
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return make_context(window_spec(), root, tmp_path / "run", VerifyOptions(sandbox_preference="none"))
