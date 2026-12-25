from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from leanc.backends.cbmc.library_models import called_library_functions, library_models, model_sections
from leanc.backends.cbmc.object_sizes import ObjectSizes, object_sizes
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.rules.clang_tree import children, parsed_tree
from leanc.rules.library_models import OWN_MODELS
from leanc.toolchain.tools import find_cbmc, find_clang

TOOL_TIMEOUT_S = 480
HEADERS = ("ctype.h", "errno.h", "math.h", "stdio.h", "stdlib.h", "string.h", "strings.h", "time.h", "arpa/inet.h")
_MODEL_RE = re.compile(r"^(?!static)([\w ]+?[ *]+)(\w+)\((.*)\)\n\{", re.MULTILINE)
UNWINDING = ("--unwind", "65", "--unwinding-assertions")
WRITTEN = "as the loop writes it"
REACHED = "reached"
HOLDS = {WRITTEN: "SUCCESS", REACHED: "FAILURE"}
LOST = {WRITTEN: "FAILURE", REACHED: "FAILURE"}
SIZES_PROGRAM = """#include <stdlib.h>
#include <string.h>
void *__CPROVER_allocate(__CPROVER_size_t, __CPROVER_bool);
struct record { int id; char name[12]; };
struct list { int used; struct record records[3]; char note[]; };
int main(void)
{
    __CPROVER_size_t n;
    %s
    return 0;
}
"""
KNOWN_PLACES = """#include <stdlib.h>
#include <string.h>
RECORD;
enum { SIZE = sizeof(struct record) * COUNT };
int main(void)
{
    for (int at = 0; at < SIZE; at++) {
        for (int n = 1; n <= SIZE - at; n++) {
            unsigned char before[SIZE], source[SIZE];
#ifdef HEAP
            unsigned char *bytes = malloc(COUNT * sizeof(struct record));
#else
            struct record records[COUNT];
            unsigned char *bytes = (unsigned char *)records;
#endif
            for (int i = 0; i < SIZE; i++) bytes[i] = before[i];
            memcpy(bytes + at, source, n);
            for (int i = 0; i < SIZE; i++)
                __CPROVER_assert(bytes[i] == (i >= at && i < at + n ? source[i - at] : before[i]), "as the loop writes it");
        }
    }
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
RECORDS = {
    "members of several sizes": ("struct record { short a; int b; char c; }", 1),
    "an array of records": ("struct record { int a; short b, c; }", 2),
    "a record of the heap": ("struct record { long a; char b[3]; short c; }", 1, "-DHEAP"),
    "records of the heap": ("struct record { short a; char b, c; }", 3, "-DHEAP"),
    "records in a record": ("struct record { struct { short a, b; } v[2]; int c; }", 1),
    "a complex number": ("struct record { short a; _Complex float b; }", 1),
    "a packed record": ("struct __attribute__((packed)) record { char a; long b; short c; }", 1),
}


def run_tool(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)


def symbol_table(directory: Path, *arguments: str) -> SymbolTable:
    table = parse_symbol_table(run_tool([str(find_cbmc()), *arguments, *SHOW_SYMBOL_TABLE], directory).stdout)
    assert not isinstance(table, str), table
    return table


def models_text(table: SymbolTable, objects: ObjectSizes | None = None, *, malloc_may_fail: bool = False) -> str:
    called, defined = called_library_functions([table])
    models = library_models(called, defined, malloc_may_fail=malloc_may_fail, objects=lambda: objects or object_sizes([table]))
    return "" if models is None else models.text


def outcomes(directory: Path, program: tuple[str, ...], text: str | None) -> dict[str, str]:
    unit = directory / "library_models.i"
    if text is not None:
        unit.write_text(text)
    argv = [str(find_cbmc()), *program, *([] if text is None else [str(unit)]), *UNWINDING, "--json-ui"]
    proc = run_tool(argv, directory)
    listed = [message["result"] for message in json.loads(proc.stdout) if "result" in message]
    assert len(listed) == 1, proc.stdout[-2000:]
    failed = {result["description"] for result in listed[0] if result["status"] != "SUCCESS"}
    assert failed <= HOLDS.keys(), failed
    return {name: "FAILURE" if name in failed else "SUCCESS" for name in HOLDS}


def library_prototypes(directory: Path) -> dict[str, str]:
    models = {name: _MODEL_RE.search(text) for name, text in model_sections().items() if name in OWN_MODELS}
    assert all(found is not None and found[2] == name for name, found in models.items())
    (directory / "unit.c").write_text("".join(f"#include <{header}>\n" for header in HEADERS), encoding="utf-8")
    dump = run_tool([str(find_clang()), "-std=gnu17", "-D_GNU_SOURCE", *AST_DUMP_FLAGS, "unit.c"], directory)
    declared = {node["name"]: node["type"]["qualType"] for node in children(parsed_tree(dump.stdout)) if node["kind"] == "FunctionDecl"}
    return declared | {name: f"{found[1]}({found[3]})" for name, found in models.items()}
