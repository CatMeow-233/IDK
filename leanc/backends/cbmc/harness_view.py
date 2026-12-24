from __future__ import annotations

import os

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import CBMC_CPROVER_DEFINE, STANDARD_FLAG_PREFIX, UNDEFINE_FLAG, macro_name
from leanc.backends.clang import preprocess_argv
from leanc.toolchain.context import BackendContext

__all__ = ["PREPROCESS_ONLY", "gnu_standard", "harness_view_argv"]

PREPROCESS_ONLY = "-E"
ISO_STANDARD_PREFIX = "c"
GNU_STANDARD_PREFIX = "gnu"


def gnu_standard(standard: str) -> str:
    return GNU_STANDARD_PREFIX + standard[1:] if standard.startswith(ISO_STANDARD_PREFIX) else standard


def harness_view_argv(clang: str, ctx: BackendContext, harness: str) -> list[str]:
    translation = compile_translation(ctx.spec)
    *options, preprocess_only, source = preprocess_argv(clang, ctx, harness)
    return [
        *options,
        STANDARD_FLAG_PREFIX + gnu_standard(translation.standard),
        CBMC_CPROVER_DEFINE,
        *(UNDEFINE_FLAG + macro_name(define) for define in translation.dropped_defines),
        f"-I{os.path.abspath(ctx.include_dir)}",
        preprocess_only,
        source,
    ]
