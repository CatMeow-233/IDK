from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TRANSLATIONS = (".zh-Hans", ".zh-Hant")
TRANSLATED_PAGES = sorted({path.name.partition(".")[0] for path in (REPO / "docs").glob("*.zh-Han[st].md")})
GUIDES = ("README", *(f"docs/{page}" for page in TRANSLATED_PAGES))
TRANSLATED_DOCUMENTS = tuple(f"{guide}{language}.md" for guide in GUIDES for language in ("", *TRANSLATIONS))
DOCUMENTS = sorted({*TRANSLATED_DOCUMENTS, *(f"docs/{path.name}" for path in (REPO / "docs").glob("*.md"))})
MAX_README_BYTES = 45_000
FENCE = "```"
HEADING_RE = re.compile(r"(#{1,6}) (.+)")
CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
LINK_TARGET_RE = re.compile(r"\]\(([^()\s]+)\)")
ABSOLUTE_LINK_RE = re.compile(r"[a-z]+:")
DROPPED_FROM_AN_ANCHOR_RE = re.compile(r"[^\w\- ]")


def _prose_and_fences(path: Path) -> tuple[list[str], int]:
    prose, fences = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(FENCE):
            fences += 1
        elif fences % 2 == 0:
            prose.append(line)
    return prose, fences


def _headings(path: Path) -> list[tuple[int, str]]:
    found = (HEADING_RE.fullmatch(line) for line in _prose_and_fences(path)[0])
    return [(len(heading[1]), heading[2]) for heading in found if heading]


def _anchors(path: Path) -> set[str]:
    return {DROPPED_FROM_AN_ANCHOR_RE.sub("", title.lower()).replace(" ", "-") for _, title in _headings(path)}


def _structure(path: Path) -> tuple[list[int], int]:
    return [level for level, _ in _headings(path)], _prose_and_fences(path)[1]


def _relative_links(path: Path) -> set[str]:
    targets = {target for line in _prose_and_fences(path)[0] for target in LINK_TARGET_RE.findall(CODE_SPAN_RE.sub("", line))}
    return {target for target in targets if not ABSOLUTE_LINK_RE.match(target)}


def _is_broken(source: Path, target: str) -> bool:
    name, _, anchor = target.partition("#")
    file = source.parent / name if name else source
    return not file.exists() or bool(anchor) and anchor not in _anchors(file)


def test_the_guide_has_translated_pages():
    assert TRANSLATED_PAGES


@pytest.mark.parametrize("guide", GUIDES)
def test_a_document_has_the_same_structure_in_three_languages(guide):
    english = _structure(REPO / f"{guide}.md")
    assert english[0] and english[1] % 2 == 0
    assert {language: _structure(REPO / f"{guide}{language}.md") for language in TRANSLATIONS} == dict.fromkeys(TRANSLATIONS, english)


@pytest.mark.parametrize("document", TRANSLATED_DOCUMENTS)
def test_a_translated_document_has_links(document):
    assert _relative_links(REPO / document)


@pytest.mark.parametrize("document", DOCUMENTS)
def test_every_relative_link_leads_to_a_file_and_a_heading(document):
    assert sorted(link for link in _relative_links(REPO / document) if _is_broken(REPO / document, link)) == []


@pytest.mark.parametrize("language", ("", *TRANSLATIONS))
def test_a_readme_stays_short(language):
    assert (REPO / f"README{language}.md").stat().st_size < MAX_README_BYTES
