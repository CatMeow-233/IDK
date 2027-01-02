from __future__ import annotations

import re

from leanc.backends.cbmc.symbol_table import PSEUDO_FILE_PREFIX

__all__ = ["LINE_MARKER_RULE", "LINE_MARKER_RULE_ID", "line_marker_problems"]

LINE_MARKER_RULE_ID = "line-marker"
LINE_MARKER_RULE = (
    "holds # lines that change where CBMC 5.95.1 places text or what it checks: text under a line marker whose name is "
    "empty or starts with < or a backslash, a # that does not start a line marker, #pragma or #ident line as the "
    "preprocessor writes them (CBMC also takes a line marker after blanks, in the middle of a line and with a line "
    "word), or a #pragma CPROVER line (it switches CBMC's checks off for the text after it, also from a header); CBMC "
    "records what text without a file declares without a file, and the checks that reject declared CBMC built-ins and "
    "bind every name to the unit defining it read symbols by file, so no inductive verdict is possible (remove the "
    "line directive or the pragma)"
)

MARKER_START = "#"
NAME_QUOTE = '"'
NAME_ESCAPE = "\\"
UNREADABLE_NAME_STARTS = (PSEUDO_FILE_PREFIX, NAME_ESCAPE)
RAW_STRING_PREFIX = 'R"'
MAX_SHOWN_CHARS = 60
NO_MARKER = "no line marker"
_WRITTEN_MARKER_RE = re.compile(r'# \d+ "((?:[^"\\]|\\.)*)"(?: \d)*')
_KEPT_DIRECTIVE_RE = re.compile(r"#(?:pragma|ident)\b")
_CPROVER_PRAGMA_RE = re.compile(r"#pragma[ \t\x08\r]*CPROVER")
_LITERAL_RE = re.compile(r'"(?:[^"\\]|\\.)*"' + "|" + r"'(?:[^'\\]|\\.)*'")


def _name_cbmc_reads(written_name: str) -> str:
    return written_name.split(NAME_QUOTE, 1)[0]


def _names_a_file(written_name: str) -> bool:
    name = _name_cbmc_reads(written_name)
    return bool(name) and not name.startswith(UNREADABLE_NAME_STARTS)


def _marker_start_outside_literals(line: str) -> bool:
    if MARKER_START not in line:
        return False
    code = line if RAW_STRING_PREFIX in line else _LITERAL_RE.sub("", line)
    return MARKER_START in code


def _shown(line: str) -> str:
    return line.strip()[:MAX_SHOWN_CHARS]


def line_marker_problems(pp: str) -> list[str]:
    problems: list[str] = []
    marker = NO_MARKER
    located = False
    reported = False
    for number, line in enumerate(pp.split("\n"), start=1):
        if line.startswith(MARKER_START):
            written = _WRITTEN_MARKER_RE.fullmatch(line)
            if written is not None:
                marker, located, reported = line, _names_a_file(written.group(1)), False
            elif _KEPT_DIRECTIVE_RE.match(line) is None:
                problems.append(f"preprocessed line {number}: a # line the preprocessor does not write: {_shown(line)}")
            elif _CPROVER_PRAGMA_RE.match(line) is not None:
                problems.append(f"preprocessed line {number}: a #pragma CPROVER line: {_shown(line)}")
            continue
        if _marker_start_outside_literals(line):
            problems.append(f"preprocessed line {number}: a # that does not start the line: {_shown(line)}")
        if line.strip() and not located and not reported:
            problems.append(f"preprocessed line {number}: text under {marker}: {_shown(line)}")
            reported = True
    return problems
