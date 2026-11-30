from __future__ import annotations

import pytest

from leanc.lang.preprocessed_text import without_comments

KEPT = {
    "string_with_comment_opener": 'char *s = "/* not a comment";\n# 1 "a.h" 1\n',
    "char_with_quote": "char q = '\"'; /* gone */\n# 1 \"a.h\" 1\n",
    "escaped_quote": 'char *s = "\\"/*";\n# 1 "a.h" 1\n',
    "backslash_line_end": '#define NOTE \\\n# 1 "a.h" 1\n',
    "unterminated_char": "#define Q '\n# 1 \"a.h\" 1\n",
}


@pytest.mark.parametrize("name", sorted(KEPT))
def test_lines_outside_comments_stay_as_they_are(name):
    text = KEPT[name]
    kept = without_comments(text)
    assert kept.split("\n")[1] == '# 1 "a.h" 1'
    assert len(kept) == len(text) and kept.count("\n") == text.count("\n")


def test_comment_text_is_blanked_line_by_line():
    text = 'int a; /*\n# 1 "a.h" 1\n*/ int b; // # 1 "b.h" 1\n'
    assert without_comments(text) == "int a;   \n           \n   int b;               \n"
