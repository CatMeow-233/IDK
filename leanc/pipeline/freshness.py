from __future__ import annotations

from collections.abc import Iterable

from leanc.foundation.errors import LeanCError
from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.models import RunRecord, VerificationResult
from leanc.foundation.status import Status, is_success
from leanc.foundation.workspace import Workspace
from leanc.specs.loader import load_spec, spec_hash
from leanc.toolchain.context import snapshot_files

STALE_SUCCESS_STATUS = Status.UNKNOWN
UNREADABLE_FILE = "unreadable"


def _current_hash(ws: Workspace, rel: str) -> str | None:
    try:
        return sha256_bytes(ws.read_bytes(rel)) if ws.exists(rel) else None
    except (LeanCError, OSError):
        return UNREADABLE_FILE


def changed_files(ws: Workspace, verified: VerificationResult, rels: Iterable[str]) -> list[str]:
    return [rel for rel in rels if _current_hash(ws, rel) != verified.source_hashes.get(rel)]


def _spec_drift_and_listed_files(spec_path: str, verified_hash: str) -> tuple[list[str], list[str]]:
    try:
        current = load_spec(spec_path)
    except LeanCError:
        return [f"{spec_path} (spec unreadable)"], []
    if spec_hash(current) != verified_hash:
        return [f"{spec_path} (spec content)"], []
    return [], snapshot_files(current)


def stale_files(record: RunRecord) -> list[str]:
    vr = record.verification
    if vr is None or not vr.source_hashes or not record.project_root:
        return []
    try:
        ws = Workspace(record.project_root)
    except LeanCError:
        return sorted(vr.source_hashes)
    drift, listed = [], []
    if record.spec_path and vr.spec_hash:
        drift, listed = _spec_drift_and_listed_files(record.spec_path, vr.spec_hash)
    return drift + changed_files(ws, vr, dict.fromkeys([*vr.source_hashes, *listed]))


def status_for_workspace(status: Status, stale: list[str]) -> Status:
    return STALE_SUCCESS_STATUS if stale and is_success(status) else status
