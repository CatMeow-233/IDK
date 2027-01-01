from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from leanc.lang.clang_ast import FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import REFERENCE, inner, is_automatic, nodes
from leanc.rules.clang_tree import RefusedCode, source_offset

__all__ = ["CASES", "LABEL", "SKIPPED_DECLARATION", "refuse_skipped_declarations"]

SKIPPED_DECLARATION = (
    "a jump to this label skips the declaration of `{name}`, which is used after it: CBMC then gives `{name}` the value it has on the way "
    "through the declaration, while the build finds any value there; declare `{name}` before the jump, or before the switch"
)
GOTO, COMPUTED_GOTO, LABEL, LABEL_ADDRESS = "GotoStmt", "IndirectGotoStmt", "LabelStmt", "AddrLabelExpr"
SWITCH, BLOCK, DECLARATIONS = "SwitchStmt", "CompoundStmt", "DeclStmt"
CASES = frozenset({"CaseStmt", "DefaultStmt"})
LOOPS = frozenset({"ForStmt", "WhileStmt", "DoStmt"})
SCOPES = LOOPS | {SWITCH, BLOCK}

Scope = tuple[dict, ...]


@dataclass(frozen=True)
class _Place:
    position: int
    scope: Scope
    node: dict


@dataclass(frozen=True)
class _End:
    entered: _Place
    switch: _Place | None


def _declared_before_the_switch_by_cbmc(switch: dict) -> Iterator[dict]:
    body = inner(switch)[-1]
    for statement in inner(body) if body["kind"] == BLOCK else []:
        if statement["kind"] in CASES:
            return
        if statement["kind"] == DECLARATIONS and len(inner(statement)) == 1:
            yield from inner(statement)


def _nodes_run_once(loop: dict) -> int:
    first = inner(loop)[0]
    return sum(1 for _ in nodes(first)) if first["kind"] == DECLARATIONS else 0


@dataclass
class _Function:
    labels: dict[str, _Place] = field(default_factory=dict)
    jumps: list[tuple[_Place, str]] = field(default_factory=list)
    computed_jumps: list[_Place] = field(default_factory=list)
    label_addresses: list[str] = field(default_factory=list)
    loops: list[tuple[int, int]] = field(default_factory=list)
    declared: dict[str, int] = field(default_factory=dict)
    scope_ends: dict[str, int] = field(default_factory=dict)
    references: dict[str, list[int]] = field(default_factory=dict)

    def read(self, function: dict) -> None:
        pending: list[dict | _End] = [function]
        scope: Scope = ()
        switch: _Place | None = None
        position = 0
        while pending:
            node = pending.pop()
            if isinstance(node, _End):
                self.scope_ends.update((variable["id"], position) for variable in scope[len(node.entered.scope) :])
                if node.entered.node["kind"] in LOOPS:
                    self.loops.append((node.entered.position + _nodes_run_once(node.entered.node) + 1, position))
                scope, switch = node.entered.scope, node.switch
                continue
            position += 1
            here = _Place(position, scope, node)
            self.read_jump(here, switch)
            if node["kind"] in SCOPES:
                pending.append(_End(here, switch))
            if node["kind"] == SWITCH:
                switch = _Place(position, (*scope, *_declared_before_the_switch_by_cbmc(node)), node)
            elif node["kind"] == VAR_DECL and is_automatic(node):
                self.declared[node["id"]] = position
                scope = (*scope, node)
            elif node["kind"] == REFERENCE:
                self.references.setdefault(node["referencedDecl"]["id"], []).append(position)
            pending.extend(reversed(inner(node)))

    def read_jump(self, here: _Place, switch: _Place | None) -> None:
        node = here.node
        if node["kind"] == GOTO:
            self.jumps.append((here, node["targetLabelDeclId"]))
        elif node["kind"] == COMPUTED_GOTO:
            self.computed_jumps.append(here)
        elif node["kind"] == LABEL_ADDRESS:
            self.label_addresses.append(node["labelDeclId"])
        elif node["kind"] == LABEL:
            self.labels[node["declId"]] = here
        elif node["kind"] in CASES and switch is not None:
            self.labels[node["id"]] = here
            self.jumps.append((switch, node["id"]))

    def first_position_after(self, target: int, variable: str, backwards: list[tuple[int, int]]) -> int:
        inside = [(source, to) for source, to in backwards if self.declared[variable] < to]
        first, before = target, None
        while first != before:
            before = first
            first = min([first, *(to for source, to in inside if first <= source)])
        return first

    def skipped(self) -> Iterator[tuple[_Place, dict]]:
        computed = [(source, label) for source in self.computed_jumps for label in self.label_addresses]
        jumps = [(source, self.labels[label]) for source, label in (*self.jumps, *computed)]
        backwards = [(end, begin) for begin, end in self.loops]
        backwards += [(source.position, target.position) for source, target in jumps if target.position < source.position]
        for source, target in jumps:
            visible = {variable["id"] for variable in source.scope}
            for variable in target.scope:
                name, last = variable["id"], self.scope_ends[variable["id"]]
                if name in visible or not self.references.get(name):
                    continue
                first = self.first_position_after(target.position, name, backwards)
                if any(first <= used <= last for used in self.references[name]):
                    yield target, variable


def refuse_skipped_declarations(root: dict) -> None:
    for function in nodes(root):
        if function["kind"] == FUNCTION_DECL:
            read = _Function()
            read.read(function)
            for target, variable in read.skipped():
                raise RefusedCode(SKIPPED_DECLARATION.format(name=variable["name"]), source_offset(target.node))
