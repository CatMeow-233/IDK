from __future__ import annotations

from itertools import chain

from leanc.backends.c_interface import INTERFACE_MAX_OUTPUT_BYTES, unit_ast_argv
from leanc.backends.syntax_trees import MissingTree, unit_declarations
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.verdict import Verdict
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import FUNCTION_DECL, KIND_KEY, NAME_KEY, VAR_DECL
from leanc.rules.clang_nodes import is_automatic, nodes

COMPILER_TOOL = "clang"
PURPOSE = "Lean C reads the global variables and the C constructs that WP models wrongly from it; no verdict"


def _unit_declarations(gate: WpGate, compiler: str, rel: str) -> list[dict] | Verdict:
    argv = unit_ast_argv(compiler, gate.ctx, rel, gate.work / "syntax-tree")
    limits = Limits(timeout_s=gate.limits.timeout_s, max_output_bytes=INTERFACE_MAX_OUTPUT_BYTES)
    proc = gate.ctx.run(argv, limits=limits, cwd=gate.snapshot)
    gate.invocations.append(proc.to_invocation(COMPILER_TOOL))
    declarations = unit_declarations(proc, rel, gate.snapshot)
    if isinstance(declarations, MissingTree):
        return Verdict(Outcome.TIMEOUT if declarations.timed_out else Outcome.ERROR, f"{declarations.problem}: {PURPOSE}")
    return declarations


def project_declarations(gate: WpGate) -> dict[str, list[dict]] | Verdict:
    compiler = gate.ctx.tools.clang
    if not compiler:
        return Verdict(Outcome.ERROR, f"clang not found, so there is no syntax tree of the code: {PURPOSE}")
    declarations: dict[str, list[dict]] = {}
    for rel in gate.spec.sources.editable:
        read = _unit_declarations(gate, compiler, rel)
        if isinstance(read, Verdict):
            return read
        declarations[rel] = read
    return declarations


def _static_variables(function: dict) -> list[str]:
    declared = [node for node in nodes(function) if node[KIND_KEY] == VAR_DECL and not is_automatic(node)]
    return [f"{function[NAME_KEY]}_{node[NAME_KEY]}" for node in declared]


def global_variables(declarations: dict[str, list[dict]]) -> tuple[str, ...]:
    names: set[str] = set()
    for node in chain.from_iterable(declarations.values()):
        if node[KIND_KEY] == VAR_DECL:
            names.add(node[NAME_KEY])
        elif node[KIND_KEY] == FUNCTION_DECL:
            names.update(_static_variables(node))
    return tuple(sorted(names))
