from __future__ import annotations

import shutil
from collections.abc import Iterable
from pathlib import Path

from leanc.foundation.workspace import Workspace


def _reject_symlinked_targets(ws: Workspace, rels: Iterable[str]) -> None:
    for rel in rels:
        ws.resolve(rel)


def write_back_sources(ws: Workspace, sources: dict[str, str], backup: Path) -> list[str]:
    _reject_symlinked_targets(ws, sources)
    written: list[str] = []
    for rel, content in sources.items():
        if ws.exists(rel):
            backup_file = backup / rel
            backup_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ws.resolve(rel, must_exist=True), backup_file)
        if not ws.exists(rel) or ws.read_bytes(rel) != content.encode("utf-8"):
            ws.write_text(rel, content)
            written.append(rel)
    return written
