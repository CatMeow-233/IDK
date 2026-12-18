from __future__ import annotations

import os
import re

from leanc.toolchain.tools import clang_major, find_tool, tool_version

DWARFDUMP_ENV = "LEANC_LLVM_DWARFDUMP"
DWARFDUMP_NAME = "llvm-dwarfdump"
DWARFDUMP_NOT_FOUND = (
    f"{DWARFDUMP_NAME} not found; install the LLVM tools of the compiler's release or point {DWARFDUMP_ENV} at "
    "the binary (the cbmc gate reads the record layouts clang compiled from its debug information)"
)

_LLVM_MAJOR_RE = re.compile(r"LLVM version (\d+)\.")


def llvm_major(version_line: str | None) -> int | None:
    found = _LLVM_MAJOR_RE.search(version_line or "")
    return int(found.group(1)) if found else None


def _usable(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def _candidates(clang: str | None, major: int | None) -> list[str]:
    candidates: list[str] = []
    if clang:
        candidates.append(os.path.join(os.path.dirname(os.path.realpath(clang)), DWARFDUMP_NAME))
    if major is not None:
        candidates += [f"/usr/lib/llvm-{major}/bin/{DWARFDUMP_NAME}", f"/usr/bin/{DWARFDUMP_NAME}-{major}"]
        candidates.append(find_tool(f"{DWARFDUMP_NAME}-{major}") or "")
    candidates.append(find_tool(DWARFDUMP_NAME) or "")
    return [candidate for candidate in dict.fromkeys(candidates) if candidate and _usable(candidate)]


def find_llvm_dwarfdump(clang: str | None, clang_version: str | None) -> str | None:
    if os.environ.get(DWARFDUMP_ENV):
        return find_tool(DWARFDUMP_NAME, DWARFDUMP_ENV)
    major = clang_major(clang_version)
    usable = _candidates(clang, major)
    for candidate in usable:
        if major is not None and llvm_major(tool_version(candidate)) == major:
            return candidate
    return usable[0] if usable else None


def dwarfdump_problem(dwarfdump: str | None, dwarfdump_version: str | None, clang_version: str | None) -> str | None:
    if not dwarfdump:
        return DWARFDUMP_NOT_FOUND
    wanted, found = clang_major(clang_version), llvm_major(dwarfdump_version)
    if wanted is None or found != wanted:
        return (
            f"{DWARFDUMP_NAME} at {dwarfdump} reports {dwarfdump_version or 'no version'}, which is not the LLVM "
            f"release of the compiler ({clang_version or 'no version'}); point {DWARFDUMP_ENV} at the matching binary"
        )
    return None
