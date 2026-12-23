from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from leanc.backends.wp.argv import build_typing_argv
from leanc.backends.wp.installation import tool_path
from leanc.rules.constant_sites import array_bound_check, constant_sites, rewritten
from leanc.toolchain.framac import find_framac

pytestmark = pytest.mark.usefixtures("needs_framac")

PRELUDE = "struct s { char c; int i; };\n"
SIZE = "sizeof(struct s)"
SIZE_AS_SHOWN = "sizeof ( struct s )"
PLACES = {
    "bound of an object": "char a[@];",
    "bound of a typedef": "typedef char b[@];",
    "bound of a member": "struct c { char m[@]; };",
    "bound of a local array": "int d(void) { char m[@]; m[0] = 1; return m[0]; }",
    "bound of a parameter": "int e(int m[@]);",
    "bound of a compound literal": "int f(void) { return ((int[@]){1})[0]; }",
    "enumerator": "enum g { G = @ };",
    "width of a bit-field": "struct h { int m : @; };",
    "static assertion": "_Static_assert(@ < 20, \"i\");",
    "initialiser": "unsigned long j = @;",
    "designator": "int k[20] = { [@] = 3 };",
    "case label": "int l(int n) { switch (n) { case @: return 1; default: return 0; } }",
    "code no path reaches": "int m(int n) { if (0) { return (int)@; } return n; }",
    "unused static function": "static int n(void) { return (int)@; }",
    "operand of sizeof": "unsigned long o(void) { return sizeof(char[@]); }",
    "alignment of a member": "struct p { char m __attribute__((aligned(@))); };",
    "alignment specifier": "_Alignas(@) char q;",
    "control of a generic selection": "int r(int n) { return _Generic(@, unsigned long: n, default: 0); }",
    "offset subscript": "struct t { int m[20]; }; unsigned long u(void) { return __builtin_offsetof(struct t, m[@]); }",
}
UNSELECTED_ARM = "int f(int n) { return _Generic(n, int: n, long: @); }"


def _accepted(tmp_path: Path, code: str, value: int) -> bool:
    text = f'# 1 "unit.c"\n{PRELUDE}{code.replace("@", SIZE)}\n'
    sites = {number: site for number, site in enumerate(constant_sites(text, lambda name: name)) if site.text == SIZE_AS_SHOWN}
    assert sites
    path = tmp_path / "unit.i"
    path.write_text(rewritten(text, sites, array_bound_check(dict.fromkeys(sites, value))))
    framac = find_framac()
    argv = build_typing_argv(framac, path)
    return subprocess.run(argv, env={"PATH": tool_path(framac)}, capture_output=True, text=True, check=False).returncode == 0


def test_the_right_value_is_accepted_in_every_place(tmp_path):
    assert _accepted(tmp_path, "\n".join(PLACES.values()), 8)


@pytest.mark.parametrize("name", PLACES)
def test_a_wrong_value_is_refused_in_every_place(tmp_path, name):
    assert not _accepted(tmp_path, PLACES[name], 16)


def test_the_arm_a_generic_selection_does_not_take_is_not_read(tmp_path):
    assert _accepted(tmp_path, UNSELECTED_ARM, 16)


def test_an_operand_frama_c_does_not_fold_is_refused(tmp_path):
    before, after = array_bound_check({0: 4})(0)
    path = tmp_path / "unit.i"
    path.write_text(f"unsigned long f(int n) {{ return {before}sizeof(char[n]){after}; }}\n")
    framac = find_framac()
    argv = build_typing_argv(framac, path)
    done = subprocess.run(argv, env={"PATH": tool_path(framac)}, capture_output=True, text=True, check=False)
    assert done.returncode != 0 and "side-effects" in done.stdout
