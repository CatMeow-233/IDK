from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.front_end_words import WordSite, verified_text_word_sites
from leanc.toolchain.context import BackendContext

__all__ = ["DIVERGENT_WORDS", "FRONT_END_WORD_RULE_ID", "FrontEndWords", "check_front_end_words", "front_end_words"]

NUL = "\0"
FRONT_END_WORD_RULE_ID = "front-end-word"
DIVERGENT_WORDS = "holds words that clang and CBMC read differently"
CONSEQUENCE = "so CBMC would analyse another program than clang compiles (no verified verdict)"


def _described(site: WordSite) -> str:
    return site.message if site.origin is None else f"{site.origin.file}:{site.origin.line}: {site.message}"


@dataclass(frozen=True)
class FrontEndWords:
    sites: tuple[WordSite, ...]

    def listed(self) -> list[str]:
        return [_described(site) for site in self.sites]

    def gap_reasons(self) -> list[str]:
        if not self.sites:
            return []
        shown = "; ".join(self.listed()[:MAX_LISTED_ITEMS])
        more = f" (+{len(self.sites) - MAX_LISTED_ITEMS} more)" if len(self.sites) > MAX_LISTED_ITEMS else ""
        return [f"the verified text {DIVERGENT_WORDS} ({shown}{more}), {CONSEQUENCE}"]

    def diagnostics(self) -> list[Diagnostic]:
        return [
            Diagnostic(
                tool=TOOL,
                rule_id=FRONT_END_WORD_RULE_ID,
                severity="warning",
                message=site.message,
                location=None if site.origin is None else Location(file=site.origin.file, line=site.origin.line),
            )
            for site in self.sites
        ]


def _snapshot_file(ctx: BackendContext) -> Callable[[str], bool]:
    cwd, root = os.path.abspath(ctx.snapshot_dir), os.path.realpath(ctx.snapshot_dir)

    @cache
    def in_snapshot(name: str) -> bool:
        return NUL in name or Path(os.path.realpath(os.path.join(cwd, name))).is_relative_to(root)

    return in_snapshot


def front_end_words(ctx: BackendContext, verified_texts: list[str]) -> FrontEndWords:
    in_snapshot = _snapshot_file(ctx)
    sites = [site for text in verified_texts for site in verified_text_word_sites(text, in_snapshot)]
    return FrontEndWords(tuple(dict.fromkeys(sites)))


def check_front_end_words(ctx: BackendContext, inputs: ProgramInputs) -> FrontEndWords:
    return front_end_words(ctx, [Path(unit).read_text(encoding="utf-8") for unit in inputs.as_preprocessed])
