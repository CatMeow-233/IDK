from __future__ import annotations

import subprocess
import time

import pytest

from leanc.rules.outside_macros import FEATURE_TEST_MACROS, UnitFiles, defined_macro_read, project_macro_read
from leanc.rules.preprocessor import Origin

TYPES = "/usr/include/types.h"
WORDS = "/usr/include/words.h"
FILES = {
    TYPES: "#ifndef _TYPES_H\n#define _TYPES_H 1\n#define __JOIN(a, b) a __PART b\n/* window */\ntypedef unsigned __u16;\n#endif\n",
    WORDS: "__JOIN(int, words);\n",
}
COMMENTS_AFTER_A_HASH = 28
SECONDS_FOR_ONE_FILE = 5.0
COMMENT_START_ONLY_LEANC_SEES = {
    "in a header name": "#if __has_include(<w/*local.h>)\n#endif\n",
    "in a header name behind a comparison": "#if A > 0 || __has_include(<w/*local.h>)\n#endif\n",
    "behind a quote in a header name": '#if __has_include(<a"b>) || __has_include("a/*")\n#endif\n',
    "behind a backslash that ends a header name": '#if __has_include("w\\") || __has_include("a/*b")\n#endif\n',
    "behind a comment that began in a header name": "#if __has_include(<a//b>) /* one\n' */ || '/*'\n#endif\n",
    "in a raw string of a skipped branch": '#if 0\nR"x(" /*)x"\n#endif\n',
    "in a trigraph literal of a skipped branch": "#if 0\n'??'/*'\n#endif\n",
}
PREPROCESSORS = (("clang", "-std=c17"), ("gcc", "-std=gnu17"))
INCLUDE_TYPES_AT = '# 1 "a.c"\n# {line} "a.c"\n# 1 "/usr/include/types.h" 1 3\ntypedef unsigned x;\n# {after} "a.c" 2\n'


def _read(own: str, preprocessed: str, command_line: str = "", **files: str):
    texts = {**FILES, "a.c": own, **{name.replace("_", "."): text for name, text in files.items()}}
    outside = UnitFiles(lambda name: None if name.startswith("/") else name, texts.get)
    return project_macro_read(preprocessed, outside, command_line)


def _include_types_after(own: str):
    line = own.count("\n") + 1
    return _read(own, INCLUDE_TYPES_AT.format(line=line, after=line + 1))


@pytest.mark.parametrize(
    "change",
    [
        "#define __u16 char\n",
        "#undef __u16\n",
        "#define unsigned signed\n",
        "#define _TYPES_H\n",
        "#define __PART(x) x\n",
        "  # \tdefine __u16\n",
        "%:define __u16 char\n",
        "#/* a */define/* b\n */__u16 char\n",
        "#def\\\nine __u\\\n16 char\n",
        "//??/\n#define __u16 char\n",
        "#def??/\nine __u16 char\n",
        "#/* *??/\n/ */define __u16 char\n",
        "#ifndef __clang__\n#define __u16 char\n#endif\n",
        "char *raw = R\"x( \" )x\" \"/*\";\n#define __u16 char\n/* */\n",
        "int mark = '??'/*';\n#define __u16 char\n/* */\n",
    ],
)
def test_a_macro_an_outside_file_reads_later_is_found(change):
    found = _include_types_after(change)
    assert found is not None and found.reader == TYPES and found.changed.file == "a.c"
    assert change.split("\n")[found.changed.line - 1].strip()


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("before", COMMENT_START_ONLY_LEANC_SEES.values(), ids=COMMENT_START_ONLY_LEANC_SEES)
def test_a_macro_behind_a_comment_start_a_compiler_does_not_read_is_found(before):
    text = f"{before}#define __u16 char\n/* */\n"
    argvs = [[compiler, standard, "-E", "-dM", "-x", "c", "-"] for compiler, standard in PREPROCESSORS]
    outputs = [subprocess.run(argv, input=text, capture_output=True, text=True, timeout=60, check=False).stdout for argv in argvs]
    assert any("#define __u16 char" in output for output in outputs)
    assert _include_types_after(text) is not None


@pytest.mark.parametrize(
    "harmless",
    ["", "int __u16;\n", "/* #undef __u16 */\n", "/*\n#define __u16 char\n*/\n", "// it's off: #define __u16\n",
     "/* see <https://www.gnu.org/licenses/>\n#undef __u16 */\n", '#include <a.h> /* "a" -> #undef __u16 */\n',
     "#if __has_include(<sys/types.h>) // -> #undef __u16\n#endif\n", "#if 0\n#define __u16 char\n#endif\n",
     "#define Q(a) ((a) < '0' && (a) > 1)\n/* #undef __u16 */\n",
     "#define W_SLOT 3\n", "#define __u16x char\n", "#define __JOIN(a, b) a\n", "#define window 4\n", "#define a 5\n", "#define b(x) x\n",
     *(f"#define {name} 1\n" for name in sorted(FEATURE_TEST_MACROS))],
)
def test_a_macro_no_outside_file_reads_is_not(harmless):
    assert _include_types_after(harmless) is None


@pytest.mark.parametrize("last", ["", "int mark = '??';\n"], ids=["certain", "uncertain"])
def test_a_box_of_comments_is_read_in_bounded_time(last):
    started = time.process_time()
    assert _include_types_after("//####\n" + "/* licence */\n" * COMMENTS_AFTER_A_HASH + last) is None
    assert time.process_time() - started < SECONDS_FOR_ONE_FILE


def test_only_a_change_above_the_include_counts():
    own = "#define A\n#define __u16 char\n"
    assert _read(own, INCLUDE_TYPES_AT.format(line=2, after=3)) is None
    found = _read(own, INCLUDE_TYPES_AT.format(line=3, after=4))
    assert (found.macro, found.changed.line) == ("__u16", 2)


def test_every_line_of_a_header_left_before_counts():
    text = '# 1 "a.c"\n# 1 "w.h" 1\n# 2 "a.c" 2\n# 1 "/usr/include/types.h" 1 3\n# 3 "a.c" 2\n'
    found = _read("", text, w_h="\n\n\n#define __u16 char\n")
    assert (found.changed.file, found.changed.line) == ("w.h", 4)


def test_a_name_in_the_macro_of_an_earlier_outside_file_counts():
    own = "\n#define __PART extern\n"
    text = INCLUDE_TYPES_AT.format(line=1, after=2) + '# 3 "a.c"\n# 1 "/usr/include/words.h" 1 3\n# 4 "a.c" 2\n'
    found = _read(own, text)
    assert (found.macro, found.reader) == ("__PART", WORDS)


@pytest.mark.parametrize(
    ("line", "read"),
    [
        ("#define __PREREQ(maj, min) ((maj) > 2 || (min))", False),
        ("#define __PREREQ( maj , /* ) */ \\\nmin ) min ## maj", False),
        ("#define __PREREQ(maj, min...) min", False),
        ("#define __LEAST (min)", True),
        ("#define __LEAST/**/(min) 1", True),
        ("#define __LEAST(a) min(a, 1)", True),
        ("#if min", True),
    ],
)
def test_the_parameter_of_an_outside_macro_is_no_read(line, read):
    found = _read("#define min(a, b) a\n", INCLUDE_TYPES_AT.format(line=2, after=3), **{TYPES: f"{line}\n"})
    assert (found is not None) is read


def test_a_name_in_a_value_of_the_command_line_counts():
    text = '# 2 "a.c"\n# 1 "/usr/include/words.h" 1 3\n# 3 "a.c" 2\n'
    assert _read("#define W_PICK char\n", text) is None
    assert _read("#define W_PICK char\n", text, "c17 W_PICK").macro == "W_PICK"


def test_an_outside_file_that_cannot_be_read_reads_every_macro():
    text = '# 2 "a.c"\n# 1 "/gone.h" 1 3\n# 3 "a.c" 2\n'
    assert _read("", text) is None
    assert _read("#define W_SLOT 3\n", text).reader == "/gone.h"


@pytest.mark.parametrize(
    ("defined", "own", "types", "found"),
    [
        ("__u16", "", FILES[TYPES], "__u16"),
        ("__PART", "", FILES[TYPES], "__PART"),
        ("window", "", FILES[TYPES], None),
        ("W_SLOT", "int x = W_SLOT;\n", FILES[TYPES], None),
        ("W_SLOT", "", None, "W_SLOT"),
    ],
)
def test_a_define_of_the_command_line_an_outside_file_reads_is_found(defined, own, types, found):
    files = UnitFiles(lambda name: None if name.startswith("/") else name, {TYPES: types, "a.c": own}.get)
    read = defined_macro_read(INCLUDE_TYPES_AT.format(line=1, after=2), files, {defined: Origin("compile.defines", 0)})
    assert (read and (read.macro, read.reader)) == (found and (found, TYPES))
