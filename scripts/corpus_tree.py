from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

PYTHON_SUFFIX = ".py"
SHADOW_ENTRY = "leanc"
LENGTH_BYTES = 8
DIGEST_HEX_CHARS = 64
UTF8 = "utf-8"
EXECUTABLE_BYTE = b"\x01"
PLAIN_BYTE = b"\x00"


class CorpusTreeError(RuntimeError):
    pass


def _is_plain_dir(path: Path) -> bool:
    return stat.S_ISDIR(path.lstat().st_mode)


def _plain_subdirs(root: Path) -> list[Path]:
    entries = sorted(root.iterdir())
    odd = [p.name for p in entries if not _is_plain_dir(p)]
    if odd:
        raise CorpusTreeError(f"{root}: entries that are not plain directories: {', '.join(odd)}")
    return entries


def project_dirs(root: Path) -> dict[str, Path]:
    if not root.exists() or not _is_plain_dir(root):
        raise CorpusTreeError(f"no corpus projects directory {root}")
    return {
        f"{set_dir.name}/{project.name}": project
        for set_dir in _plain_subdirs(root)
        for project in _plain_subdirs(set_dir)
    }


def _walk(project: Path) -> list[tuple[str, Path, os.stat_result]]:
    found = []
    pending = [project]
    while pending:
        current = pending.pop()
        for entry in current.iterdir():
            info = entry.lstat()
            if stat.S_ISDIR(info.st_mode):
                pending.append(entry)
            found.append((entry.relative_to(project).as_posix(), entry, info))
    return sorted(found)


def round_trips_utf8(name: str) -> bool:
    return name.encode(UTF8, "replace").decode(UTF8) == name


def name_problem(name: str) -> str | None:
    if not round_trips_utf8(name):
        return f"name not UTF-8 {ascii(name)}"
    if not name.isprintable():
        return f"name not printable {ascii(name)}"
    return None


def _entry_problem(relative: str, info: os.stat_result) -> str | None:
    unusable_name = name_problem(relative)
    if unusable_name is not None:
        return unusable_name
    if stat.S_ISLNK(info.st_mode):
        return f"symlink {relative}"
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        return f"special file {relative}"
    if relative == SHADOW_ENTRY:
        return f"top-level entry {relative}"
    if stat.S_ISREG(info.st_mode) and relative.endswith(PYTHON_SUFFIX):
        return f"python file {relative}"
    return None


def project_problems(project: Path) -> list[str]:
    return [p for p in (_entry_problem(rel, info) for rel, _, info in _walk(project)) if p is not None]


def _framed(data: bytes) -> bytes:
    return len(data).to_bytes(LENGTH_BYTES, "big") + data


def _executable_byte(info: os.stat_result) -> bytes:
    return EXECUTABLE_BYTE if info.st_mode & stat.S_IXUSR else PLAIN_BYTE


def tree_digest(project: Path) -> str:
    digest = hashlib.sha256()
    for relative, path, info in _walk(project):
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode):
            raise CorpusTreeError(f"{project}: not a regular file: {relative}")
        digest.update(_framed(relative.encode(UTF8)))
        digest.update(_executable_byte(info))
        digest.update(_framed(path.read_bytes()))
    return digest.hexdigest()
