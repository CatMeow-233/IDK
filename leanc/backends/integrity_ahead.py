from __future__ import annotations

import os
from pathlib import Path

from leanc.backends.clang import object_name, preprocess_argv
from leanc.backends.flag_arity import start_flag_arity
from leanc.backends.object_tools import SectionTools, object_format, symbol_listing_argv
from leanc.backends.stack_check import StackCheck
from leanc.foundation.runner import Limits
from leanc.toolchain.context import BackendContext

__all__ = ["start_compiler_checks", "start_object_listings"]


def start_compiler_checks(ctx: BackendContext, limits: Limits, snapshot: Path, stack: StackCheck) -> None:
    start_flag_arity(ctx, stack.compiler, limits)
    for rel in ctx.spec.sources.editable:
        ctx.ahead(preprocess_argv(stack.compiler, ctx, rel), limits=limits, cwd=snapshot)
        stack.start_ahead(rel)


def start_object_listings(
    ctx: BackendContext, limits: Limits, snapshot: Path, object_root: Path, nm: str | None, sections: SectionTools
) -> None:
    for rel in ctx.spec.sources.editable:
        path = os.path.realpath(object_root / object_name(rel))
        fmt = object_format(path)
        tool = sections.select(fmt)
        for argv in (symbol_listing_argv(nm, path, fmt) if nm else None, tool.argv(path) if tool else None):
            if argv is not None:
                ctx.ahead(argv, limits=limits, cwd=snapshot)
