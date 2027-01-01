from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.backends.cbmc.text_agreement import snapshot_file
from leanc.foundation.models import Diagnostic, Location
from leanc.rules.front_end_words import WordSite, verified_text_word_sites
from leanc.specs.compile_options import CharSignedness, requested_char_signedness
from leanc.toolchain.context import BackendContext

__all__ = ["DIVERGENT_WORDS", "FRONT_END_WORD_RULE_ID", "FrontEndWords", "check_front_end_words", "front_end_words"]

FRONT_END_WORD_RULE_ID = "front-end-word"
DIVERGENT_WORDS = "holds words that clang and CBMC read differently"
CONSEQUENCE = "so CBMC would analyse another program than clang compiles (no verified verdict)"


def _described(site: WordSite) -> str:
    return site.message if site.origin is None else f"{site.origin.file}:{site.origin.line}: {site.message}"


@dataclass(frozen=True)
class FrontEndWords:
    sites: tuple[WordSite, ...]
    in_the_harness: tuple[WordSite, ...] = ()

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


def front_end_words(ctx: BackendContext, texts: list[str]) -> FrontEndWords:
    project_file = snapshot_file(ctx)
    char_is_unsigned = requested_char_signedness(ctx.spec.compile.flags) is CharSignedness.UNSIGNED
    sites = [
        site
        for text in texts
        for site in verified_text_word_sites(text, lambda name: project_file(name) is not None, char_is_unsigned=char_is_unsigned)
    ]
    return FrontEndWords(tuple(dict.fromkeys(sites)))


def check_front_end_words(ctx: BackendContext, inputs: ProgramInputs) -> FrontEndWords:
    texts = [Path(unit).read_text(encoding="utf-8") for unit in inputs.as_preprocessed]
    found = front_end_words(ctx, texts)
    return replace(found, in_the_harness=front_end_words(ctx, texts[-1:]).sites) if found.sites else found
