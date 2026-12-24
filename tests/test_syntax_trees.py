from __future__ import annotations

import subprocess

import pytest

from leanc.backends.cbmc.evaluation_order import open_order
from leanc.backends.cbmc.operand_conversions import GCC_TEXT_FLAGS
from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_unit
from leanc.rules.clang_tree import RefusedCode, parsed_tree
from leanc.toolchain.tools import find_clang

SOURCE = "src/w.c"
TEXT = f"# 1 \"{SOURCE}\"\nstatic int next(int *at) {{{{ *at += 1; return 0; }}}}\n{{kind}} sum(int x) {{{{ return x + next(&x); }}}}\n"


def tree_of(tmp_path, text: str) -> dict:
    (tmp_path / "unit.c").write_text(text, encoding="utf-8")
    argv = [str(find_clang()), "-std=gnu17", *GCC_TEXT_FLAGS, *AST_DUMP_FLAGS, "unit.c"]
    return parsed_tree(subprocess.run(argv, cwd=tmp_path, capture_output=True, text=True, check=True).stdout)


@pytest.mark.parametrize("kind", ["double", "_Float64"])
def test_a_function_whose_type_the_compiler_spells_with_a_macro_is_read(tmp_path, needs_clang, kind):
    text = TEXT.format(kind=kind)
    unit = project_unit(SOURCE, tree_of(tmp_path, text), text, tmp_path)
    assert set(unit.functions) == {"next", "sum"} and open_order([unit]).listed() == [f"{SOURCE}:2"]


def test_code_before_any_line_marker_belongs_to_the_source(tmp_path, needs_clang):
    text = TEXT.format(kind="double").partition("\n")[2]
    unit = project_unit(SOURCE, tree_of(tmp_path, text), text, tmp_path)
    assert open_order([unit]).listed() == [f"{SOURCE}:2"]


@pytest.mark.parametrize("code", ["int count;", "int next(void);"])
def test_code_without_a_readable_place_is_not_left_out(tmp_path, needs_clang, code):
    text = f"# 1 \"{SOURCE}\"\n{code}\n"
    tree = tree_of(tmp_path, text)
    tree["inner"][-1]["range"]["begin"] = {"anotherLoc": {"offset": 14}}
    with pytest.raises(RefusedCode, match="no readable place for (count|next)"):
        project_unit(SOURCE, tree, text, tmp_path)
