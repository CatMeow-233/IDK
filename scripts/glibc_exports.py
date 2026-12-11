from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field

LIBRARIES = ("libc.so.6", "libm.so.6", "libresolv.so.2")
EXPORT_TIMEOUT_S = 120
NM_EXPORT_FLAGS = ("-D", "--defined-only")
VERSION_TAG_TYPE = "A"
DEFAULT_VERSION_MARK = "@@"
COMPAT_VERSION_MARK = "@"
NM_FIELDS = 3
EXPORTS_DESCRIPTION = (
    "plus the default-version dynamic symbols (nm -D --defined-only: unversioned or @@, not version tags of type A, "
    "not compat-only @ symbols) of the glibc shared libraries a default link uses, each resolved through clang "
    "-print-file-name: "
)


@dataclass
class ExportScan:
    names: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)


def exports_description(libraries: tuple[str, ...] = LIBRARIES) -> str:
    return EXPORTS_DESCRIPTION + ", ".join(libraries)


def _tool_failure(what: str, error: subprocess.TimeoutExpired | OSError) -> str:
    return f"{what}: the tool did not run to completion ({type(error).__name__}: {error})"


def _run(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(argv, capture_output=True, timeout=EXPORT_TIMEOUT_S, check=False)


def resolve_library(clang: str, library: str) -> tuple[str | None, str | None]:
    what = f"cannot resolve {library} through {clang} -print-file-name"
    try:
        proc = _run([clang, f"-print-file-name={library}"])
    except (subprocess.TimeoutExpired, OSError) as error:
        return None, _tool_failure(what, error)
    path = proc.stdout.decode("utf-8", "replace").strip()
    if proc.returncode != 0 or not os.path.isabs(path) or not os.path.isfile(path):
        return None, f"{what}: the compiler printed {path!r} (exit {proc.returncode}), not an existing absolute file"
    return path, None


def default_version_exports(listing: str) -> tuple[frozenset[str], bool]:
    names: set[str] = set()
    versioned = False
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) != NM_FIELDS or fields[1] == VERSION_TAG_TYPE:
            continue
        symbol = fields[2]
        if DEFAULT_VERSION_MARK in symbol:
            versioned = True
            names.add(symbol.split(DEFAULT_VERSION_MARK, 1)[0])
        elif COMPAT_VERSION_MARK in symbol:
            versioned = True
        else:
            names.add(symbol)
    return frozenset(names), versioned


def library_exports(clang: str, nm: str, library: str, scan: ExportScan) -> None:
    path, problem = resolve_library(clang, library)
    if path is None:
        scan.problems.append(problem or f"cannot resolve {library}")
        return
    what = f"cannot list the dynamic symbols of {library} ({path}) with {nm}"
    try:
        proc = _run([nm, *NM_EXPORT_FLAGS, path])
    except (subprocess.TimeoutExpired, OSError) as error:
        scan.problems.append(_tool_failure(what, error))
        return
    if proc.returncode != 0:
        scan.problems.append(f"{what}: exit {proc.returncode}: {proc.stderr.decode('utf-8', 'replace').strip()[:200]}")
        return
    names, versioned = default_version_exports(proc.stdout.decode("utf-8", "replace"))
    if not names or not versioned:
        scan.problems.append(f"{what}: no versioned symbol in the listing, so default and compat versions cannot be told apart")
        return
    scan.names |= names


def scan_exports(clang: str, nm: str, libraries: tuple[str, ...] = LIBRARIES) -> ExportScan:
    scan = ExportScan()
    for library in libraries:
        library_exports(clang, nm, library, scan)
    return scan
