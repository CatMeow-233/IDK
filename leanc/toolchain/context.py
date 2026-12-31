from __future__ import annotations

import os
import secrets
import shutil
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.run_ahead import Beside, Command, Follow, RunAhead, SecondTry, memory_budget_mb, nothing_follows
from leanc.foundation.runner import Limits, ProcResult, minimal_env
from leanc.foundation.sandbox import Sandbox, SandboxMounts, detect_sandbox
from leanc.foundation.text import safe_name
from leanc.foundation.workspace import Workspace, normalize_relpath
from leanc.specs.compile_options import writes_one_file
from leanc.specs.model import Spec
from leanc.toolchain.environment import Toolchain, toolchain

PROJECT_MARKER = "leanc.yaml"
APPROVED_VIEW_DIR = "approved"
LOG_NAME_MAX_LENGTH = 60
SNAPSHOT_MTIME_BASE_S = 946684800
SNAPSHOT_MTIME_STRIDE_S = 2
NANOSECONDS_PER_SECOND = 1_000_000_000

SandboxPreference = Literal["auto", "none"]


def find_project_root(spec_path: Path) -> Path:
    start = spec_path.resolve().parent
    for d in (start, *start.parents):
        if (d / PROJECT_MARKER).is_file():
            return d
    return start


def _data_dir(name: str) -> Path:
    return Path(str(resources.files("leanc") / "data" / name)).resolve()


def leanc_include_dir() -> Path:
    return _data_dir("include")


def leanc_runtime_dir() -> Path:
    return _data_dir("runtime")


def leanc_wp_dir() -> Path:
    return _data_dir("wp")


def new_run_id(prefix: str = "") -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}{ts}-{secrets.token_hex(3)}"


def runs_dir(root: Path) -> Path:
    return Path(root) / ".leanc" / "runs"


@dataclass
class VerifyOptions:
    allow_unsandboxed: bool = False
    sandbox_preference: SandboxPreference = "auto"
    timeout_scale: float = 1.0
    gates: list[str] | None = None
    fail_fast: bool = False
    check_unapproved: bool = False
    jobs: int = 1


@dataclass
class BackendContext:
    spec: Spec
    project_root: Path
    ws: Workspace
    run_dir: Path
    snapshot_dir: Path
    build_dir: Path
    raw_dir: Path
    sandbox: Sandbox
    tools: Toolchain
    options: VerifyOptions = field(default_factory=VerifyOptions)
    build_epoch_s: int = 0
    shared_sources: tuple[tuple[str, ...], ...] = ()
    driver_objects: dict[str, Any] = field(default_factory=dict)
    read_units: dict[tuple[str, bool], Any] = field(default_factory=dict)
    pool: RunAhead = field(default_factory=RunAhead)
    _counter: int = 0

    @property
    def approved_dir(self) -> Path:
        return self.run_dir / APPROVED_VIEW_DIR

    @property
    def include_dir(self) -> Path:
        return leanc_include_dir()

    def include_args(self) -> list[str]:
        args = []
        for d in self.spec.sources.include_dirs:
            args.append(f"-I{d}")
        return args

    def timeout(self, seconds: float) -> float:
        return max(1.0, float(seconds) * float(self.options.timeout_scale))

    def log_name(self, stage: str, what: str) -> str:
        self._counter += 1
        safe = safe_name(what, LOG_NAME_MAX_LENGTH)
        return f"{self._counter:02d}-{stage}-{safe}"

    def mounts(self, extra_ro: list[str] | None = None) -> SandboxMounts:
        ro = [str(self.snapshot_dir), str(self.include_dir)] + list(extra_ro or [])
        rw = [str(self.build_dir), str(self.raw_dir)]
        return SandboxMounts(ro=ro, rw=rw)

    def command(
        self,
        argv: list[str],
        *,
        limits: Limits,
        cwd: Path | None = None,
        env_extra: dict[str, str] | None = None,
        stdin_data: bytes | None = None,
        sandboxed: bool = True,
        mounts: SandboxMounts | None = None,
        outputs: tuple[str, ...] = (),
        leftovers: tuple[str, ...] = (),
        second_try: SecondTry | None = None,
        beside: Beside | None = None,
    ) -> Command:
        return Command(
            argv=tuple(argv),
            cwd=str(cwd or self.snapshot_dir),
            limits=limits,
            env=minimal_env(env_extra, home=None if os.name == "nt" else "/tmp"),
            stdin_data=stdin_data,
            sandbox=self.sandbox if (sandboxed and self.sandbox.active) else None,
            mounts=mounts if mounts is not None else self.mounts(),
            outputs=outputs,
            leftovers=leftovers,
            second_try=second_try,
            beside=beside,
        )

    def run(self, argv: list[str], **options: Any) -> ProcResult:
        return self.pool.run(self.command(argv, **options))

    def ahead(self, argv: list[str], follow: Follow = nothing_follows, **options: Any) -> None:
        self.pool.start(self.command(argv, **options), follow)

    def run_approved(
        self, argv: list[str], *, limits: Limits, env_extra: dict[str, str] | None = None, written: Path | None = None
    ) -> ProcResult:
        mounts = SandboxMounts(ro=[str(self.approved_dir), str(self.include_dir)], rw=[str(written)] if written else [])
        return self.run(argv, limits=limits, cwd=Path(os.path.abspath(self.approved_dir)), env_extra=env_extra, mounts=mounts)

    def may_execute_untrusted(self) -> tuple[bool, str]:
        if self.sandbox.active:
            return True, f"sandbox: {self.sandbox.kind}"
        if self.options.allow_unsandboxed:
            return True, "WARNING: executing untrusted code WITHOUT a sandbox (explicit --allow-unsandboxed)"
        return False, (
            "no functional sandbox available, refusing to execute untrusted programs: "
            + (self.sandbox.note or "")
            + " (pass --allow-unsandboxed to override at your own risk)"
        )

    def relrun(self, p: Path) -> str:
        return os.path.relpath(p, self.run_dir).replace("\\", "/")


def make_context(
    spec: Spec,
    project_root: Path,
    run_dir: Path,
    options: VerifyOptions | None = None,
    *,
    copied: Iterable[str] | None = None,
) -> BackendContext:
    options = options or VerifyOptions()
    ws = Workspace(project_root)
    run_dir.mkdir(parents=True, exist_ok=True)
    snapshot = run_dir / "snapshot"
    build = run_dir / "build"
    raw = run_dir / "raw"
    for d in (snapshot, build, raw, run_dir / "logs"):
        d.mkdir(parents=True, exist_ok=True)
    wanted = snapshot_files(spec) if copied is None else _distinct_relpaths(copied)
    existing = [f for f in wanted if ws.exists(f)]
    ws.copy_into(existing, snapshot)
    stamp_snapshot(spec, snapshot)
    _write_approved_view(spec, snapshot, run_dir / APPROVED_VIEW_DIR)
    return BackendContext(
        spec=spec,
        project_root=Path(project_root),
        ws=ws,
        run_dir=run_dir,
        snapshot_dir=snapshot,
        build_dir=build,
        raw_dir=raw,
        sandbox=detect_sandbox(options.sandbox_preference),
        tools=toolchain(spec.compile.compiler),
        options=options,
        build_epoch_s=int(time.time()),
        shared_sources=tuple(ws.shared_files(existing)),
        pool=_run_ahead(spec, options),
    )


def _run_ahead(spec: Spec, options: VerifyOptions) -> RunAhead:
    overlap = options.jobs > 1 and all(writes_one_file(flag) for flag in spec.compile.flags)
    return RunAhead(options.jobs, memory_budget_mb()) if overlap else RunAhead()


def _distinct_relpaths(paths: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(normalize_relpath(rel) for rel in paths))


def snapshot_files(spec: Spec) -> list[str]:
    return _distinct_relpaths([*spec.editable_paths(), *spec.protected_paths()])


def _present_snapshot_files(spec: Spec, snapshot: Path) -> list[tuple[str, Path]]:
    return [(rel, snapshot / rel) for rel in snapshot_files(spec) if (snapshot / rel).is_file()]


def stamp_snapshot(spec: Spec, snapshot: Path) -> None:
    for index, (_, path) in enumerate(_present_snapshot_files(spec, snapshot)):
        stamp = (SNAPSHOT_MTIME_BASE_S + index * SNAPSHOT_MTIME_STRIDE_S) * NANOSECONDS_PER_SECOND
        os.utime(path, ns=(stamp, stamp))


def _write_approved_view(spec: Spec, snapshot: Path, view: Path) -> None:
    editable = frozenset(_distinct_relpaths(spec.editable_paths()))
    for rel in snapshot_files(spec):
        (view / rel).parent.mkdir(parents=True, exist_ok=True)
        if rel not in editable and (snapshot / rel).is_file():
            shutil.copy2(snapshot / rel, view / rel)


def shared_mtime_seconds(spec: Spec, snapshot: Path) -> list[tuple[str, ...]]:
    by_second: dict[int, list[str]] = {}
    for rel, path in _present_snapshot_files(spec, snapshot):
        by_second.setdefault(path.stat().st_mtime_ns // NANOSECONDS_PER_SECOND, []).append(rel)
    return [tuple(group) for group in by_second.values() if len(group) > 1]


def snapshot_hashes(ctx: BackendContext) -> dict[str, str]:
    present = sorted(_present_snapshot_files(ctx.spec, ctx.snapshot_dir))
    return {rel: sha256_bytes(path.read_bytes()) for rel, path in present}
