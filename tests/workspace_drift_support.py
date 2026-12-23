from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path

from leanc.cli import main
from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import Status
from leanc.foundation.workspace import Workspace
from leanc.specs.loader import load_spec, spec_hash
from leanc.toolchain.context import snapshot_files

Edit = Callable[[Path], None]


def no_edit(_root: Path) -> None:
    return None


def append_bytes(rel: str, data: bytes) -> Edit:
    return lambda root: (root / rel).write_bytes((root / rel).read_bytes() + data)


def replace_text(rel: str, old: str, new: str) -> Edit:
    def edit(root: Path) -> None:
        text = (root / rel).read_text()
        assert old in text
        (root / rel).write_text(text.replace(old, new))

    return edit


def move_behind_a_symlink(rel: str) -> Edit:
    def edit(root: Path) -> None:
        (root / rel).rename(root / "moved.c")
        (root / rel).symlink_to(root / "moved.c")

    return edit


class ScriptedVerify:
    def __init__(self, steps: Iterable[tuple[Status, Edit]]):
        self.steps = list(steps)

    def __call__(self, spec_path, *, project_root, run_id, candidate=None, **_options) -> VerificationResult:
        status, edit_after_the_snapshot = self.steps.pop(0)
        root = Path(project_root)
        spec = load_spec(spec_path)
        snapshot = {rel: (root / rel).read_bytes() for rel in snapshot_files(spec) if Workspace(root).exists(rel)}
        snapshot |= {rel: text.encode() for rel, text in (candidate or {}).items()}
        edit_after_the_snapshot(root)
        return VerificationResult(
            run_id=run_id,
            status=status,
            spec_hash=spec_hash(spec),
            source_hashes={rel: sha256_bytes(data) for rel, data in snapshot.items()},
        )


def approved_spec(root: Path) -> str:
    spec = str(root / "spec.yaml")
    assert main(["spec", "approve", spec, "--by", "tester", "--yes"]) == 0
    return spec


def run_json(capsys, *argv: str) -> tuple[int, dict]:
    capsys.readouterr()
    exit_status = main([*argv, "--json"])
    return exit_status, json.loads(capsys.readouterr().out)
