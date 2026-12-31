from __future__ import annotations

import subprocess

from leanc.backends.clang import compile_command, object_path
from leanc.toolchain.context import BackendContext


def translated_as(ctx: BackendContext, source: str) -> BackendContext:
    (rel,) = ctx.spec.sources.editable
    other = ctx.run_dir / "other.c"
    other.write_text(source, encoding="utf-8")
    argv = [str(other) if argument == rel else argument for argument in compile_command(ctx, rel, object_path(ctx, rel))]
    subprocess.run(argv, cwd=ctx.snapshot_dir, check=True, capture_output=True)
    return ctx
