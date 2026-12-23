from __future__ import annotations

from itertools import chain

from leanc.backends.c_interface import INTERFACE_MAX_OUTPUT_BYTES, file_role, unit_ast_argv
from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.model_gaps import overridden_initializers
from leanc.backends.wp.verdict import Verdict
from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.lang.clang_ast import (
    FUNCTION_DECL,
    KIND_KEY,
    NAME_KEY,
    PLACE_KEY,
    RECORD_DECL,
    STATIC_STORAGE,
    STORAGE_CLASS_KEY,
    SYSTEM_ROLES,
    TYPEDEF_DECL,
    VAR_DECL,
    ClangAstError,
    FileRole,
    placed_declarations,
)
from leanc.rules.clang_nodes import inner, is_automatic, is_scalar, nodes, taken_addresses, type_text, variables

COMPILER_TOOL = "clang"
NO_WARNINGS = frozenset({"-w", "--no-warnings"})
WARN_ABOUT_OVERRIDDEN_INITIALIZERS = ("-Wno-error", "-Winitializer-overrides")
OUTSIDE_THE_PROJECT = SYSTEM_ROLES | {FileRole.PSEUDO}
TYPE_DECLARATIONS = frozenset({RECORD_DECL, TYPEDEF_DECL})
PURPOSE = "Lean C reads the global variables and the C constructs that WP models wrongly from it; no verdict"


def _unit_declarations(gate: WpGate, compiler: str, rel: str) -> list[dict] | Verdict:
    *options, source = unit_ast_argv(compiler, gate.ctx, rel, gate.work / "syntax-tree")
    argv = [*(option for option in options if option not in NO_WARNINGS), *WARN_ABOUT_OVERRIDDEN_INITIALIZERS, source]
    limits = Limits(timeout_s=gate.limits.timeout_s, max_output_bytes=INTERFACE_MAX_OUTPUT_BYTES)
    proc = gate.ctx.run(argv, limits=limits, cwd=gate.snapshot)
    gate.invocations.append(proc.to_invocation(COMPILER_TOOL))
    if not proc.ok or proc.output_truncated:
        reason = proc.error or ("timed out" if proc.timed_out else redacted_excerpt(proc.stderr) or f"exit {proc.exit_code}")
        return Verdict(
            Outcome.TIMEOUT if proc.timed_out else Outcome.ERROR,
            f"clang printed no complete syntax tree of {rel} ({reason}): {PURPOSE}",
        )
    try:
        declarations = placed_declarations(proc.stdout)
    except ClangAstError as error:
        return Verdict(Outcome.ERROR, f"the syntax tree clang printed of {rel} cannot be read ({error}): {PURPOSE}")
    gate.code_gaps += overridden_initializers(proc.stderr)
    return [
        node
        for node in declarations
        if node[KIND_KEY] in TYPE_DECLARATIONS
        or file_role(node[PLACE_KEY][0], gate.snapshot, frozenset()) not in OUTSIDE_THE_PROJECT
    ]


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


def _named_by_frama_c(declaration: dict) -> list[tuple[str, dict]]:
    if declaration[KIND_KEY] != FUNCTION_DECL:
        return [(declaration[NAME_KEY], declaration)] if declaration[KIND_KEY] == VAR_DECL else []
    static = [node for node in nodes(declaration) if node[KIND_KEY] == VAR_DECL and not is_automatic(node)]
    return [(f"{declaration[NAME_KEY]}_{node[NAME_KEY]}", node) for node in static]


def _may_be_pointed_to(variable: dict, addressed: set[str]) -> bool:
    is_static_scalar = variable.get(STORAGE_CLASS_KEY) == STATIC_STORAGE and is_scalar(variable) and "[" not in type_text(variable)
    return not is_static_scalar or variable[NAME_KEY] in addressed


def global_variables(declarations: dict[str, list[dict]]) -> tuple[str, ...]:
    names: set[str] = set()
    for unit in declarations.values():
        operands = [operand for node in unit for address in taken_addresses(node) for operand in inner(address)]
        addressed = {variable[NAME_KEY] for operand in operands for variable in variables(operand)}
        declared = chain.from_iterable(map(_named_by_frama_c, unit))
        names |= {name for name, variable in declared if _may_be_pointed_to(variable, addressed)}
    later_copies = {f"{name}_{copy}" for name in names for copy in range(len(declarations) - 1)}
    return tuple(sorted(names | later_copies))
