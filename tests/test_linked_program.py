from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from goto_pipeline_support import tool

from leanc.backends.cbmc.library_models import OWN_MODELS, inductive_library
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.inductive.linked_program import AS_DFCC_STARTS, lost_jumps, read_functions

NONDET = "int nondet_int(void);\nstatic int one(int x) { return x & 1; }\nstatic int two(int x) { return x & 3; }\n"
LOST = {
    "a while loop first in a branch": "if (c) { while (n > 0) n--; } else n = -1;",
    "a while loop behind an if without braces": "if (c) while (n > 0) n--;",
    "a loop first in a loop": "while (c-- > 0) { while (n > 0) n--; }",
    "a goto in front of a loop, with a call through a pointer": "int (*op)(int) = c ? one : two; if (op(c)) goto out; while (n > 0) n--; out:;",
    "a for loop without a start, with a call through a pointer": "int (*op)(int) = c ? one : two; if (op(c)) { for (; n > 0; n--) c++; }",
    "a loop without a body": "if (c) while (c) ; else n = -1;",
    "a break in front of the condition of a do loop, with a call through a pointer": "int (*op)(int) = c ? one : two; op(c); do { n--; if (n == 3) break; } while (n > 0);",
}
KEPT = {
    "a declaration in front": "if (c) { int front; while (n > 0) n--; } else n = -1;",
    "a start of a for loop": "if (c) { for (int i = 0; i < n; i++) c++; } else n = -1;",
    "a loop in the other branch": "if (c) n = -1; else { while (n > 0) n--; }",
    "a return in front": "if (c) return 1; while (n > 0) n--;",
    "a loop behind a loop": "while (c > 0) c--; while (n > 0) n--;",
    "a goto in front of a loop, without a call": "if (c) goto out; while (n > 0) n--; out:;",
    "a declaration in the condition of a do loop, with a call through a pointer": "int (*op)(int) = c ? one : two; op(c); do { n--; if (n == 3) break; } while (({ int first = 0; }), n > 0);",
}


def _functions(tmp_path: Path, text: str) -> dict:
    source, program = tmp_path / "unit.c", tmp_path / "unit.goto"
    source.write_text(text, encoding="utf-8")
    subprocess.run([tool("goto-cc"), "-o", str(program), str(source)], check=True, capture_output=True)
    listing = subprocess.run([tool("goto-instrument"), *AS_DFCC_STARTS, str(program)], check=True, capture_output=True, text=True).stdout
    functions = read_functions(listing)
    assert isinstance(functions, dict), functions
    return functions


@pytest.mark.parametrize("name", LOST)
def test_a_jump_that_goto_instrument_would_redirect_is_found(tmp_path, needs_cbmc, name):
    functions = _functions(tmp_path, f"{NONDET}int main(void) {{ int n = nondet_int(), c = nondet_int(); {LOST[name]} return n; }}\n")
    assert lost_jumps(functions) == [f"{tmp_path}/unit.c:4 in main()"]


@pytest.mark.parametrize("name", KEPT)
def test_a_jump_that_goto_instrument_keeps_is_no_problem(tmp_path, needs_cbmc, name):
    functions = _functions(tmp_path, f"{NONDET}int main(void) {{ int n = nondet_int(), c = nondet_int(); {KEPT[name]} return n; }}\n")
    assert lost_jumps(functions) == []


CALLS = """#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
int main(void)
{
    char a[9] = "abc", b[9] = "abd", *p = strdup(a);
    long r = strlen(a) + strcmp(a, b) + strncmp(a, b, 3) + strcasecmp(a, b) + strncasecmp(a, b, 2) + memcmp(a, b, 3) + atoi(a) + atol(a) + strtol(a, 0, 10);
    strcpy(a, b); strncpy(a, b, 3); strcat(a, b); strncat(a, b, 1);
    p = strchr(a, 'x'); p = strrchr(a, 'c'); free(p);
    FILE *f = fopen("x", "r");
    r += fgetc(f) + fread(a, 1, 2, f) + fwrite(a, 1, 2, f) + fscanf(f, "%d", (int *)a) + read(0, a, 3) + write(1, a, 2);
    return (int)r;
}
"""
WITH_A_LOOP = {"strlen", "strcmp", "strncmp", "strcasecmp", "memcmp", "strcpy", "strncpy", "strcat", "strncat", "strchr", "strrchr", "strtol", "fread", "read"}


def test_no_loop_of_a_model_of_cbmc_stands_behind_such_a_jump(tmp_path, needs_cbmc):
    functions = _functions(tmp_path, CALLS)
    assert WITH_A_LOOP <= functions.keys() and lost_jumps(functions) == []


def test_no_loop_of_an_own_model_stands_behind_such_a_jump(tmp_path, needs_cbmc):
    names = {name for name in OWN_MODELS if not name.startswith("__builtin")}
    library = inductive_library(names, set(), set(), object_sizes([]), assigns_ranges=True)
    models = (library.text, library.with_blocks_of_bytes() if library.with_blocks_of_bytes else "")
    for number, text in enumerate(filter(None, models)):
        (tmp_path / str(number)).mkdir()
        functions = _functions(tmp_path / str(number), text)
        assert "leanc_text_ends_in_array" in functions and lost_jumps(functions) == []


@pytest.mark.parametrize("listing", ["", "[]", "{}", json.dumps([{"functions": 3}]), json.dumps([{"functions": [{"name": "f", "instructions": [{}]}]}])])
def test_a_listing_that_cannot_be_read_is_named(listing):
    assert isinstance(read_functions(listing), str)


def test_a_literal_with_line_breaks_makes_no_jump():
    text = '        // 3 file t.c line 5 function f\n        ASSIGN p := "\\n     1: IF x THEN GOTO 1\n"\n'
    entries = [{"instructionId": "ASSIGN", "instruction": text}, {"instructionId": "END_FUNCTION", "instruction": "        // 4 no location\n        END_FUNCTION\n"}]
    functions = read_functions(json.dumps([{"functions": [{"name": "f", "instructions": entries}]}]))
    assert [instruction.target for instruction in functions["f"]] == [None, None] and lost_jumps(functions) == []
