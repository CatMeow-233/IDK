from __future__ import annotations

import json
import subprocess

import pytest

from leanc.backends.syntax_trees import file_role
from leanc.lang.clang_ast import (
    PLACE_KEY,
    ClangAstError,
    CodeOrigin,
    FileRole,
    placed_declarations,
    top_level_declared_names,
    unit_ast_facts,
)
from leanc.rules.clang_tree import RefusedCode, children, parsed_tree
from leanc.rules.system_spans import system_only_text
from leanc.toolchain.tools import find_tool

HEADER = "include/api.h"
HEADER_TEXT = b"int api(int);\nint other(int);\n#define CALL(x) strncasecmp(x)\n"
SCRATCH = "<scratch space>"
ROLES = {
    HEADER: FileRole.PROTECTED, "src/a.c": FileRole.PROJECT, "/usr/include/strings.h": FileRole.SYSTEM, SCRATCH: FileRole.PSEUDO
}


def _role(path: str) -> FileRole:
    return ROLES[path]


def _bytes(path: str) -> bytes:
    assert path == HEADER
    return HEADER_TEXT


def _loc(offset: int, length: int, file: str | None = None) -> dict:
    location = {"offset": offset, "col": 1, "tokLen": length}
    if file is not None:
        location["file"] = file
    return location


def _function(name: str, loc: dict, **extra) -> dict:
    return {"id": "0x1", "kind": "FunctionDecl", "loc": loc, "range": {"begin": loc, "end": loc}, "name": name, **extra}


def _dump(*inner: dict) -> str:
    return json.dumps({"id": "0x0", "kind": "TranslationUnitDecl", "loc": {}, "range": {"begin": {}, "end": {}}, "inner": list(inner)})


def _facts(*inner: dict):
    return unit_ast_facts(_dump(*inner), _role, _bytes)


def test_file_name_is_inherited_from_the_previous_location():
    facts = _facts(_function("api", _loc(4, 3, HEADER)), _function("other", _loc(18, 5)))
    assert facts.protected_declared == {"api", "other"}


def test_included_from_does_not_move_the_cursor():
    first = _loc(0, 6, "/usr/include/strings.h") | {"includedFrom": {"file": HEADER}}
    facts = _facts(_function("strcmp", first), _function("bcmp", _loc(40, 4)))
    assert set(facts.system_declared) == {"strcmp", "bcmp"} and not facts.protected_declared


def test_static_and_asm_labelled_declarations_are_not_declared():
    static = _function("api", _loc(4, 3, HEADER), storageClass="static")
    labelled = _function("other", _loc(18, 5), inner=[{"id": "0x2", "kind": "AsmLabelAttr"}])
    assert not _facts(static, labelled).protected_declared


def test_implicit_declarations_are_builtins():
    facts = _facts(_function("strspn", {}, isImplicit=True))
    assert facts.implicit_declared == {"strspn"}


@pytest.mark.parametrize(
    "inner",
    [
        [_function("api", {"offset": 4, "file": HEADER})],
        [_function("wrong", _loc(4, 5, HEADER))],
        [_function("api", _loc(4, 3))],
    ],
    ids=["no-tokLen", "token-mismatch", "no-file"],
)
def test_malformed_locations_are_errors(inner):
    with pytest.raises(ClangAstError):
        _facts(*inner)


@pytest.mark.parametrize("dump", ["not json", "[]", '{"kind": "FunctionDecl"}', '{"kind": "TranslationUnitDecl", "inner": 3}'])
def test_malformed_dumps_are_errors(dump):
    with pytest.raises(ClangAstError):
        unit_ast_facts(dump, _role, _bytes)


def _reference(name: str, begin: dict, kind: str = "FunctionDecl") -> dict:
    return {"id": "0x5", "kind": "DeclRefExpr", "range": {"begin": begin, "end": begin}, "referencedDecl": {"id": "0x6", "kind": kind, "name": name}}


def _body(*references: dict) -> dict:
    return {"id": "0x3", "kind": "FunctionDecl", "loc": _loc(0, 1, "src/a.c"), "range": {"begin": _loc(0, 1), "end": _loc(2, 1)},
            "name": "f", "inner": [{"id": "0x4", "kind": "CompoundStmt", "inner": list(references)}]}


def test_header_macro_call_is_header_code():
    begin = {"spellingLoc": _loc(46, 11, HEADER), "expansionLoc": _loc(10, 4, "src/a.c")}
    [reference] = _facts(_body(_reference("strncasecmp", begin))).references["strncasecmp"]
    assert reference.origin is CodeOrigin.PROTECTED_HEADER and reference.spelled_call


def test_reference_spelled_in_editable_code_is_other_code():
    [reference] = _facts(_body(_reference("mkfifo", _loc(5, 6, "src/a.c")))).references["mkfifo"]
    assert reference.origin is CodeOrigin.OTHER


def test_reference_spelled_and_expanded_in_a_system_header_is_system_code():
    begin = _loc(3, 6, "/usr/include/strings.h")
    [reference] = _facts(_body(_reference("strtol", begin))).references["strtol"]
    assert reference.origin is CodeOrigin.SYSTEM


def test_top_level_names_of_a_system_only_dump():
    dump = _dump(_function("bcmp", _loc(0, 4, "/usr/include/strings.h")), {"id": "0x9", "kind": "TypedefDecl", "name": "size_t"})
    assert top_level_declared_names(dump) == {"bcmp"}


def test_system_only_text_keeps_markers_and_line_count():
    text = '# 1 "src/a.c"\nint x;\n# 1 "/usr/include/strings.h" 1 3 4\nint bcmp(void);\n# 3 "src/a.c" 2\nint y;'
    kept = system_only_text(text, _role)
    assert kept.split("\n") == ['# 1 "src/a.c"', "", '# 1 "/usr/include/strings.h" 1 3 4', "int bcmp(void);", '# 3 "src/a.c" 2', ""]


def test_file_roles(tmp_path):
    snapshot = tmp_path / "snap"
    (snapshot / "include").mkdir(parents=True)
    (snapshot / HEADER).write_text("int api(int);\n")
    (snapshot / "include" / "alias.h").symlink_to(snapshot / HEADER)
    protected = frozenset({snapshot / HEADER})
    assert file_role(HEADER, snapshot, protected) is FileRole.PROTECTED
    assert file_role("include/alias.h", snapshot, protected) is FileRole.PROTECTED
    assert file_role("src/a.c", snapshot, protected) is FileRole.PROJECT
    assert file_role("/usr/include/stdio.h", snapshot, protected) is FileRole.SYSTEM
    assert file_role("../outside.h", snapshot, protected) is FileRole.SYSTEM
    assert file_role("/proc/self/cwd/include/api.h", snapshot, protected) is FileRole.ALIASED
    assert file_role("<scratch space>", snapshot, protected) is FileRole.PSEUDO


def test_real_dump_ignores_line_directives(needs_clang, tmp_path):
    (tmp_path / "include").mkdir()
    (tmp_path / HEADER).write_text("int api(int);\n#define DECLARE(n) int n(void)\nstruct ops { int (*mkfifo)(void); };\n")
    source = '#include "api.h"\n#line 1 "include/api.h"\nint forged(void);\n# 2 "include/api.h" 3\nint forged2(void);\nDECLARE(made);\n'
    (tmp_path / "src.c").write_text(source)
    clang = find_tool("clang")
    dump = subprocess.run([clang, "-Iinclude", "-fsyntax-only", "-Xclang", "-ast-dump=json", "src.c"], cwd=tmp_path,
                          capture_output=True, text=True, check=True).stdout
    protected = frozenset({tmp_path / HEADER})
    facts = unit_ast_facts(dump, lambda path: file_role(path, tmp_path, protected), lambda path: (tmp_path / path).read_bytes())
    assert facts.protected_declared == {"api"}
    assert {"forged", "forged2", "made", "mkfifo"}.isdisjoint(facts.protected_declared)


def test_too_deeply_nested_dump_is_an_error():
    with pytest.raises(ClangAstError):
        unit_ast_facts("[" * 200000 + "]" * 200000, _role, _bytes)


def _variable(name: str, loc: dict) -> dict:
    return {"id": "0x7", "kind": "VarDecl", "loc": loc, "range": {"begin": loc, "end": loc}, "name": name, "storageClass": "extern"}


def test_editable_declarations_are_recorded_at_any_depth():
    block_scope = _body(_variable("hidden", _loc(1, 6, "src/a.c")))
    facts = _facts(_variable("mkfifo", _loc(0, 6, "src/a.c")), block_scope, _function("api", _loc(4, 3, HEADER)))
    assert {"mkfifo", "hidden", "f"} <= facts.editable_declared
    assert "api" not in facts.editable_declared


def test_a_file_name_printed_once_holds_for_the_nodes_after_it():
    def node(**place):
        return {"kind": "VarDecl", "name": "v", "range": {"begin": {"col": 1, "tokLen": 1, **place}, "end": {}}}

    macro = {"spellingLoc": {"offset": 1, "col": 1, "tokLen": 1, "file": "a.h"},
             "expansionLoc": {"offset": 7, "col": 1, "tokLen": 1, "file": "b.c"}}
    expanded = {"kind": "VarDecl", "name": "v", "range": {"begin": macro, "end": {}}}
    built_in = {"kind": "TypedefDecl", "name": "t", "loc": {}, "range": {"begin": {}, "end": {}}}
    nested = {**node(offset=9), "inner": [node(offset=11, file="c.h")]}
    tree = {"kind": "TranslationUnitDecl", "inner": [built_in, node(offset=0, file="a.c"), node(offset=5), expanded, nested, node(offset=3)]}
    placed = placed_declarations(json.dumps(tree))
    assert [item[PLACE_KEY] for item in placed] == [("a.c", 0), ("a.c", 5), ("b.c", 7), ("b.c", 9), ("c.h", 3)]


@pytest.mark.parametrize("dump", ["", "[]", '{"kind": "FunctionDecl"}', '{"kind": "TranslationUnitDecl", "inner": 3}'])
def test_a_dump_that_is_no_syntax_tree_is_refused(dump):
    with pytest.raises(ClangAstError):
        placed_declarations(dump)


def test_functions_with_a_body_outside_headers_are_the_editable_definitions():
    body = {"id": "0x4", "kind": "CompoundStmt"}
    facts = _facts(
        _function("api", _loc(4, 3, HEADER), inner=[body]),
        _function("strcmp", _loc(0, 6, "/usr/include/strings.h"), inner=[body]),
        _function("prototype", _loc(1, 9, "src/a.c"), inner=[{"id": "0x5", "kind": "ParmVarDecl"}]),
        _function("defined", _loc(30, 7), storageClass="static", inner=[{"id": "0x6", "kind": "ParmVarDecl"}, body]),
        _function("given", {"spellingLoc": _loc(0, 6, "src/a.c"), "expansionLoc": _loc(60, 5)}, inner=[body]),
        _function("header_macro", {"spellingLoc": _loc(60, 5, HEADER), "expansionLoc": _loc(90, 5, "src/a.c")}, inner=[body]),
        _function("pasted", {"spellingLoc": _loc(0, 6, SCRATCH), "expansionLoc": _loc(120, 5, "src/a.c")}, inner=[body]),
        _function("pasted_in_header", {"spellingLoc": _loc(9, 16, SCRATCH), "expansionLoc": _loc(60, 5, HEADER)}, inner=[body]),
        _function("pasted_in_system", {"spellingLoc": _loc(9, 16, SCRATCH), "expansionLoc": _loc(60, 5, "/usr/include/strings.h")}, inner=[body]),
    )
    assert facts.editable_defined == {"defined", "given", "header_macro", "pasted"}
    assert facts.protected_defined_in == {"api": HEADER, "pasted_in_header": HEADER}


def test_children_under_another_key_are_found_or_the_tree_is_refused():
    place = {"range": {"begin": {"col": 1, "tokLen": 1, "offset": 0, "file": "a.c"}, "end": {}}}
    values = {"kind": "InitListExpr", "array_filler": [{"kind": "ImplicitValueInitExpr"}, {"kind": "CallExpr"}]}
    tree = {"kind": "TranslationUnitDecl", "inner": [{"kind": "VarDecl", **place, "inner": [values]}]}
    ((read,),) = map(children, placed_declarations(json.dumps(tree)))
    assert [child["kind"] for child in children(read)] == ["ImplicitValueInitExpr", "CallExpr"]
    values["body"] = values.pop("array_filler")
    with pytest.raises(ClangAstError, match="unknown key 'body'"):
        placed_declarations(json.dumps(tree))
    with pytest.raises(RefusedCode, match="unknown key 'body'"):
        parsed_tree(json.dumps(tree))
