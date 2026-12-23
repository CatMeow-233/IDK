from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import NamedTuple

from leanc.backends.cbmc.text_agreement import PSEUDO_FILE_PREFIX, file_text, macro_read_outside
from leanc.backends.clang import define_args
from leanc.backends.wp.annotation_agreement import BACKSLASH_WORD
from leanc.backends.wp.entered_files import without_macro_lines
from leanc.lang.c_lexer import CSource
from leanc.rules.library_macros import PASTE, library_macros
from leanc.rules.outside_macros import FEATURE_TEST_MACROS, UnitFiles, defined_macro_read
from leanc.rules.preprocessor import Origin, flagged_linemarker, identifiers
from leanc.rules.project_tokens import project_tokens
from leanc.specs.compile_options import requested_standard
from leanc.toolchain.context import BackendContext

__all__ = ["LibraryRead", "LibraryReads", "active_lines", "reserved_name_argv", "reserved_names"]

ProjectFile = Callable[[str], str | None]
ActiveLines = dict[Origin, list[str]]

COMPILE_DEFINES = Origin("compile.defines", 0)
MACRO_LINE_STARTS = (["#", "define"], ["#", "undef"])
RESERVED_NAME_FLAGS = ("-fsyntax-only", "-Wno-everything", "-Werror=reserved-identifier", "-ferror-limit=0")
READ_BY_A_MACRO = "which a macro of the C library reads"
INT_CAST = ["(", "int", ")"]
NUMBER_IN_THE_BUILD = (
    "a constant of an enum type for Frama-C, most often unsigned int, and a number in the build's library, which is an int; write it as (int)NAME"
)
HIDDEN_CHANGE = "uses #pragma pop_macro, which changes a macro without a line in any preprocessed text"
_ANNOTATION_START_RE = re.compile(r"/\*@|//@")
_LOGIC_NAME_RE = re.compile(r"\\(?=[A-Za-z_])")
_ENUM_RE = re.compile(r"\benum\b[^{};]*\{([^}]*)\}")
_ENUM_CONSTANT_RE = re.compile(r"(?:^|,)\s*(\w+)")
_MACRO_WITH_ANOTHER_TEXT_RE = re.compile(r"^#define (\w+)\b(?! \1$)", re.MULTILINE)
_DEFINED_NAME_RE = re.compile(r"\s*(\w+)")
_POP_MACRO_RE = re.compile(r"\bpop_macro\b")
_RESERVED_NAME_RE = re.compile(r"^(.+?):(\d+):\d+: error: identifier '(\w+)' is reserved", re.MULTILINE)


class LibraryRead(NamedTuple):
    origin: Origin
    finding: str


def active_lines(preprocessed: str, project_file: ProjectFile) -> ActiveLines:
    lines: ActiveLines = {}
    for token in project_tokens(preprocessed, project_file):
        if not token.origin.file.startswith(PSEUDO_FILE_PREFIX):
            lines.setdefault(token.origin, []).append(token.text)
    return {origin: words if words[:2] in MACRO_LINE_STARTS else [] for origin, words in lines.items()}


def _files_with_active_macro_lines(ctx: BackendContext, project_file: ProjectFile, lines: ActiveLines) -> UnitFiles:
    changes: dict[str, dict[int, str]] = {}
    for origin, words in lines.items():
        changes.setdefault(origin.file, {})[origin.line] = " ".join(words)

    def read(name: str) -> str | None:
        file = project_file(name)
        if file is not None:
            changed = changes.get(file, {})
            return "\n".join(changed.get(number, "") for number in range(1, max(changed, default=0) + 1))
        outside = file_text(ctx)(name)
        return outside and _LOGIC_NAME_RE.sub(BACKSLASH_WORD, _ANNOTATION_START_RE.sub("\n", outside))

    return UnitFiles(project_file, read)


def _defined(ctx: BackendContext) -> dict[str, Origin]:
    names = [found[1] for entry in ctx.spec.compile.defines if (found := _DEFINED_NAME_RE.match(entry)) is not None]
    return {name: COMPILE_DEFINES for name in names if name not in FEATURE_TEST_MACROS}


class LibraryReads:
    def __init__(self, ctx: BackendContext, project_file: ProjectFile, *texts: str):
        self.ctx, self.project_file, self.texts = ctx, project_file, texts
        self.libraries = [library_macros(text, project_file) for text in texts]

    def changed_macro(self) -> LibraryRead | None:
        defined = _defined(self.ctx)
        changed = dict(defined)
        project_pastes = False
        for text in self.texts:
            lines = active_lines(text, self.project_file)
            files = _files_with_active_macro_lines(self.ctx, self.project_file, lines)
            found = macro_read_outside(self.ctx, files, text) or defined_macro_read(text, files, defined)
            if found is not None:
                return LibraryRead(found.changed, f"changes the macro {found.macro}, which {found.reader} outside the project reads")
            changed = {words[2]: origin for origin, words in lines.items() if words} | changed
            project_pastes |= any(PASTE in words for words in lines.values())
        spelled: set[str] = set()
        for file, source in self._project_sources():
            spelled |= identifiers(source.code)
            hidden = _POP_MACRO_RE.search(source.nocomment)
            if hidden is not None:
                return LibraryRead(Origin(file, source.line_of(hidden.start())), HIDDEN_CHANGE)
        for macro, origin in changed.items():
            if any(library.reads(macro, spelled, project_pastes) for library in self.libraries):
                return LibraryRead(origin, f"changes the macro {macro}, {READ_BY_A_MACRO}")
        return None

    def declared_name(self, declared: dict[str, tuple[str, int]]) -> LibraryRead | None:
        for name, (file, line) in declared.items():
            if any(name in library.named for library in self.libraries):
                return LibraryRead(Origin(self.project_file(file) or file, line), f"declares {name}, {READ_BY_A_MACRO}")
        return None

    def enum_constant_of_frama_c_only(self) -> LibraryRead | None:
        built, proved = (project_tokens(without_macro_lines(text), self.project_file) for text in self.texts)
        kept_names = {token.text for token in built} - set(_MACRO_WITH_ANOTHER_TEXT_RE.findall(self.texts[0]))
        suspects = self._enum_constants(self.texts[1]) - kept_names
        words = [token.text for token in proved]
        for at in reversed(range(len(words))):
            if words[at] in suspects and words[max(at - len(INT_CAST), 0) : at] != INT_CAST:
                return LibraryRead(proved[at].origin, f"names {words[at]}, {NUMBER_IN_THE_BUILD}")
        return None

    def _enum_constants(self, preprocessed: str) -> set[str]:
        outside, lines = False, []
        for line in without_macro_lines(preprocessed).split("\n"):
            marker = flagged_linemarker(line)
            if marker is not None:
                outside = self.project_file(marker.file) is None
            elif outside:
                lines.append(line)
        return {name for body in _ENUM_RE.findall("\n".join(lines)) for name in _ENUM_CONSTANT_RE.findall(body)}

    def _project_sources(self) -> Iterator[tuple[str, CSource]]:
        markers = (flagged_linemarker(line) for text in self.texts for line in text.split("\n"))
        for file in dict.fromkeys(self.project_file(marker.file) for marker in markers if marker is not None):
            raw = file and file_text(self.ctx)(file)
            if raw is not None:
                yield file, CSource(raw)


def reserved_name_argv(ctx: BackendContext, source: str) -> list[str]:
    spec = ctx.spec
    standard = requested_standard(spec.compile.flags) or spec.language.standard
    options = [f"-std={standard}", *define_args(spec.compile.defines), *ctx.include_args()]
    return [ctx.tools.clang, *options, *RESERVED_NAME_FLAGS, source]


def reserved_names(errors: str) -> dict[str, tuple[str, int]]:
    return {name: (file, int(line)) for file, line, name in _RESERVED_NAME_RE.findall(errors)}
