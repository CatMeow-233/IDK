from __future__ import annotations

import shutil
from pathlib import Path

from leanc.foundation.workspace import Workspace


def write_back_sources(ws: Workspace, sources: dict[str, str], backup: Path) -> list[str]:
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
