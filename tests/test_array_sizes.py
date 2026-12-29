from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from record_layout_support import HARNESS, HARNESS_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.array_sizes import CODE_IN_A_SIZE

HEAD = f'# 1 "{SOURCE}"\n'
FUNCTION = "struct bits {{ int a; }}; int g(int);\nvoid f(int n, double d, char *p, int *t, int (*call)(int), int (*calls[2])(int), int (*pairs[2][2])(int))\n{{\n    {declared};\n}}\n"
HIDDEN = {
    "int v[(int)d]": "int[(int)d]", "int v[((unsigned long)p & 3) + 1]": "int[((unsigned long)p & 3) + 1]", "int v[g(d)]": "int[g(d)]",
    "int v[calls[n](n)]": "int[calls[n](n)]", "int v[(calls[0])(n) + 1]": "int[(calls[0])(n) + 1]", "int v[(*calls[0])(n)]": "int[(*calls[0])(n)]", "int v[pairs[0][n](n)]": "int[pairs[0][n](n)]",
    "int v[n = d]": "int[n = d]", "int v[n += d]": "int[n += d]", "int v[(*call)(d)]": "int[(*call)(d)]", "int v[n][(int)d]": "int[n][(int)d]",
    "int v[(t[0] = n) - 3 < 0 ? 1 : 2]": "int[(t[0] = n) - 3 < 0 ? 1 : 2]", "int v[t[n] + (int)d]": "int[t[n] + (int)d]", "int v[((struct bits){d}).a + 1]": "int[((struct bits){d}).a + 1]",
    "int v[({ int k = d; k; })]": "int[({ int k = d; k; })]", "(void)sizeof(int[(int)d])": "int[(int)d]",
    "__typeof__(int[(int)d]) *v": "typeof(int[(int)d]) *", "int (*v)[(int)d] = 0": "int (*)[(int)d]", "typedef int v[(int)d]": "int[(int)d]",
}
SHOWN = [
    "int v[n]", "int v[(n + 1) * 2]", "int v[t[n - 1]]", "int (*v[2])(int k, int (*rows)[k])", "int v[sizeof(int) * n]", "int v[sizeof n + sizeof (n) * n]", "int v[n >= 2 ? n : 2]",
    "int v[n == 1]", "int v[-n + !n]", "int v[(int)3.5]", "int (*v)[n] = 0", "void h(int k, int (*rows)[k], int (*next)(int))", "__typeof__(({ int k[2] = {n}; k[0]; })) *v", "__typeof__(t[n] + g(1)) *v",
]
CALLED = "    unsigned total = w_tally("


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("declared", HIDDEN)
def test_code_in_the_size_of_an_array_is_refused_at_its_line(tmp_path, declared):
    problem, _ = converted(enum_context(tmp_path), HEAD + FUNCTION.format(declared=declared))
    assert is_refused_at(problem, 4, CODE_IN_A_SIZE.format(type=HIDDEN[declared])), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("declared", SHOWN)
def test_a_size_without_such_code_is_accepted(tmp_path, declared):
    result = converted(enum_context(tmp_path), HEAD + FUNCTION.format(declared=declared))[0]
    assert CODE_IN_A_SIZE.partition("`")[0] not in getattr(result, "summary", "")


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_a_size_computed_from_an_address(tmp_path, monkeypatch):
    harness = HARNESS.replace(CALLED, f"    char rows[2][((size_t)table & 1) + 1];\n    assert(rows[1] - rows[0] == 1);\n{CALLED}")
    refused = run_cbmc(layout_project(tmp_path / "refused", source=tally_source(""), harness=harness))
    assert refused.outcome is Outcome.ERROR and f"{HARNESS_FILE}:" in refused.summary, refused.summary
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=tally_source(""), harness=harness)).outcome is Outcome.PASS
