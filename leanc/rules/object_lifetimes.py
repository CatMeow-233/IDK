from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import ARRAY_DECAY, CALL, LOAD, is_automatic, parts_of_the_object, taken_addresses, variables
from leanc.rules.clang_tree import RefusedCode, Wrap, children, end_offset, nodes, shown_code, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.preprocessor import Origin, origin_lines

__all__ = [
    "COMPOUND_LITERAL", "COMPUTED_JUMP", "HOP_PREFIX", "JUMP_INSIDE_AN_EXPRESSION", "JUMP_OUT_OF_A_DECLARATION", "KEPT_BY_A_CONDITION",
    "OUTLIVES_ITS_EXPRESSION", "STATEMENTS_THAT_ARE_BLOCKS", "Kept", "around_a_call", "block_ends", "declared_in", "goto_behind",
    "may_be_jumped_over", "refuse_outliving_temporaries",
]

LABEL, GOTO, COMPUTED_GOTO = "LabelStmt", "GotoStmt", "IndirectGotoStmt"
DECLARATION, FOR, IF, DO = "DeclStmt", "ForStmt", "IfStmt", "DoStmt"
SWITCH, CASES = "SwitchStmt", frozenset({"CaseStmt", "DefaultStmt"})
STATEMENTS_THAT_ARE_BLOCKS = frozenset({IF, DO, FOR, "WhileStmt", SWITCH})
STATEMENT_EXPRESSION = "StmtExpr"
COMPOUND_LITERAL = "CompoundLiteralExpr"
TEMPORARY = "prvalue"
HOP_PREFIX = f"{INSERTED_PREFIX}hop"
VOID, NO_VALUE, POINTER = "void", "(void)0", "*"
END_OF_A_DO_LOOP = "while"
OUTLIVES_ITS_EXPRESSION = (
    "`{code}` points into a value that a function returned: the value ends with the full expression, but CBMC keeps it to the end of the "
    "block and reports no use after that; store the returned value in a variable first"
)
KEPT_BY_A_CONDITION = (
    "`{code}` keeps a compound literal of a condition or a loop step: the literal ends with the statement, but CBMC reports no use after a jump "
    "out of it; make the assignment a statement of its own"
)
COMPUTED_JUMP = (
    "CBMC computes a computed goto wrongly: it ignores side effects in `{code}`, does not end the variables of the blocks the jump leaves "
    "and mixes the variables of two rounds; use a switch"
)
JUMP_OUT_OF_A_DECLARATION = (
    "`{code}` jumps out of a declaration: CBMC does not end the variables of the blocks it leaves; write the jump as a statement of its own"
)
JUMP_INSIDE_AN_EXPRESSION = (
    "`{code}` goes back inside a statement expression: CBMC mixes the variables of two rounds, and Lean C cannot split the jump there; "
    "write a loop or a function"
)

_HOP_RE = re.compile(rf"{HOP_PREFIX}_\d+_\w+")
_SEMICOLON_RE = re.compile(rb"\s*+;")

Path = tuple[dict, ...]


class Kept(NamedTuple):
    kind: str
    name: str
    value: str | None = "0"

    @property
    def declared(self) -> str:
        return f"{self.kind}{'' if self.kind.endswith(POINTER) else ' '}{self.name}"


class _Block(NamedTuple):
    places: dict[int, int]
    objects: list[int]
    is_left_with_an_object: bool


@dataclass
class _Function:
    labels: dict[str, Path] = field(default_factory=dict)
    jumps: list[Path] = field(default_factory=list)
    pointed_to: set[str] = field(default_factory=set)
    blocks: dict[int, _Block] = field(default_factory=dict)

    def block(self, node: dict) -> _Block:
        if id(node) not in self.blocks:
            self.blocks[id(node)] = _read_block(node, self.pointed_to)
        return self.blocks[id(node)]


def _paths(root: dict) -> Iterator[Path]:
    pending: list[Path] = [(root,)]
    while pending:
        path = pending.pop()
        yield path
        pending.extend((*path, child) for child in reversed(children(path[-1])))


def _read_function(function: dict, text: str) -> _Function:
    found = _Function()
    kinds = {node["kind"] for node in nodes(function)}
    if kinds.isdisjoint({GOTO, COMPUTED_GOTO}):
        return found
    for path in _paths(function):
        if path[-1]["kind"] == LABEL:
            found.labels[path[-1]["declId"]] = path
        elif path[-1]["kind"] == GOTO:
            found.jumps.append(path)
        elif path[-1]["kind"] == COMPUTED_GOTO:
            raise RefusedCode(COMPUTED_JUMP.format(code=shown_code(text, path[-1])), source_offset(path[-1]))
    found.pointed_to = {declared["id"] for taken in taken_addresses(function) for declared in variables(children(taken)[0])}
    return found


def _declared_by(statement: dict) -> list[dict]:
    declared = children(statement) if statement["kind"] == DECLARATION else []
    return [variable for variable in declared if variable["kind"] == VAR_DECL and is_automatic(variable)]


def _read_block(node: dict, pointed_to: set[str]) -> _Block:
    declared = [_declared_by(statement) for statement in children(node)]
    literals = [_holds_a_literal(statement) for statement in children(node)]
    return _Block(
        {id(statement): index for index, statement in enumerate(children(node))},
        [index for index, holds_one in enumerate(literals) if holds_one or declared[index]],
        any(literals) or any(variable["id"] in pointed_to for variables in declared for variable in variables),
    )


def _shared_depth(jump: Path, label: Path) -> int:
    return next((depth for depth, pair in enumerate(zip(jump, label)) if pair[0] is not pair[1]), min(len(jump), len(label)))


def _statement_end(statement: dict, data: bytes) -> int:
    end = end_offset(statement)
    semicolon = _SEMICOLON_RE.match(data, end)
    return end if semicolon is None else semicolon.end()


def _round_of(function: _Function, jump: Path, label: Path, around: int, data: bytes) -> tuple[int, int]:
    node, first, last = jump[around], label[around + 1], jump[around + 1]
    block = function.block(node)
    if bisect_left(block.objects, block.places[id(first)]) < bisect_right(block.objects, block.places[id(last)]):
        return source_offset(first), source_offset(node, "end")
    return source_offset(last), _statement_end(last, data)


def _region_left(function: _Function, jump: Path, text: str, data: bytes) -> tuple[int, int] | None:
    goto, label = jump[-1], function.labels[jump[-1]["targetLabelDeclId"]]
    shared = _shared_depth(jump, label)
    around = max(depth for depth in range(shared) if jump[depth]["kind"] == FUNCTION_BODY_KIND)
    if source_offset(label[-1]) < source_offset(goto):
        if jump[around - 1]["kind"] == STATEMENT_EXPRESSION:
            raise RefusedCode(JUMP_INSIDE_AN_EXPRESSION.format(code=shown_code(text, goto)), source_offset(goto))
        return _round_of(function, jump, label, around, data)
    if not any(function.block(node).is_left_with_an_object for node in jump[shared:]):
        return None
    statement = jump[around + 1]
    if statement["kind"] == DECLARATION:
        raise RefusedCode(JUMP_OUT_OF_A_DECLARATION.format(code=shown_code(text, goto)), source_offset(goto))
    return source_offset(statement), _statement_end(statement, data)


def _blocks_left_by_jumps(function: _Function, text: str) -> list[Wrap]:
    data = text.encode("utf-8")
    hops: defaultdict[tuple[int, int], list[str]] = defaultdict(list)
    wraps: list[Wrap] = []
    for number, jump in enumerate(function.jumps):
        region = _region_left(function, jump, text, data)
        if region is not None:
            begin, end = source_offset(jump[-1], "end"), end_offset(jump[-1])
            hop = f"{HOP_PREFIX}_{number}_"
            name = data[begin:end].decode("utf-8")
            hops[region].append(f"{hop}{name}: goto {name};")
            wraps.append(Wrap(begin, begin, hop, ""))
    return wraps + [Wrap(*region, "{ ", f" }} if (0) {{ {' '.join(labels)} }}") for region, labels in hops.items()]


def goto_behind(place: Origin, text: str) -> Origin | None:
    named: defaultdict[str, list[tuple[Origin | None, str]]] = defaultdict(list)
    for line, origin in zip(text.split("\n"), origin_lines(text)):
        for hop in _HOP_RE.findall(line):
            named[hop].append((origin, line))
    pairs = (pair for places in named.values() for pair in zip(places[::2], places[1::2]))
    behind = {goto for (goto, _), (label, line) in pairs if label == place and END_OF_A_DO_LOOP not in line}
    return behind.pop() if len(behind) == 1 else None


def may_be_jumped_over(declaration: dict, block: dict, function: dict) -> bool:
    start = source_offset(declaration)

    def outside_later_switches(node: dict) -> list[dict]:
        return [] if node["kind"] == SWITCH and source_offset(node) > start else children(node)

    if any(node["kind"] in CASES and source_offset(node) > start for node in nodes(block, outside_later_switches)):
        return True
    has_a_label_behind = any(node["kind"] == LABEL and source_offset(node) > start for node in nodes(block))
    return has_a_label_behind and any(node["kind"] in (GOTO, COMPUTED_GOTO) and source_offset(node) < start for node in nodes(function))


def _inside_the_block(node: dict) -> list[dict]:
    return [] if node["kind"] == FUNCTION_BODY_KIND else children(node)


def _holds_a_literal(node: dict) -> bool:
    return any(part["kind"] == COMPOUND_LITERAL for part in nodes(node, _inside_the_block))


def _header_and_bodies(statement: dict) -> tuple[list[dict], list[dict]]:
    parts = children(statement)
    first, last = {IF: (1, len(parts)), DO: (0, 1)}.get(statement["kind"], (len(parts) - 1, len(parts)))
    return [*parts[:first], *parts[last:]], parts[first:last]


def _unmarked_blocks(statement: dict) -> Iterator[dict]:
    header, bodies = _header_and_bodies(statement)
    if any(map(_holds_a_literal, header)):
        yield statement
    yield from filter(_holds_a_literal, bodies)


def block_ends(root: dict, text: str) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    functions = [node for node in children(root) if node["kind"] == FUNCTION_DECL]
    wraps = [wrap for function in functions for wrap in _blocks_left_by_jumps(_read_function(function, text), text)]
    literals = {
        source_offset(block): block
        for node in nodes(root)
        if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS
        for block in _unmarked_blocks(node)
    }
    return (*wraps, *(Wrap(place, _statement_end(block, data), "{ ", " }") for place, block in literals.items()))


def _outside_calls(node: dict) -> list[dict]:
    return [] if node["kind"] == CALL else children(node)


def _keeps_a_literal(node: dict) -> bool:
    return node.get("opcode") == "=" and any(part["kind"] == COMPOUND_LITERAL for part in nodes(node, _outside_calls))


def _repeated_header(statement: dict) -> list[dict]:
    header, _ = _header_and_bodies(statement)
    return [part for part in header if statement["kind"] != FOR or part is not statement["inner"][0]]


def declared_in(block: dict, declarations: str) -> Wrap:
    start = source_offset(block) + block["range"]["begin"]["tokLen"]
    return Wrap(start, start, "", f" {declarations.rstrip()}")


def around_a_call(
    call: dict, block: dict, variables: Iterable[Kept], result: tuple[str, str] | None = None, asserted: Iterable[tuple[str, str]] = (),
    prototypes: str = "",
) -> tuple[Wrap, tuple[Wrap, ...]]:
    own, kept, given = [], "", ""
    if result is not None:
        kind, name = result
        own, kept, given = ([], "", f", {NO_VALUE}") if kind == VOID else ([Kept(kind, name)], f"{name} = ", f", {name}")
    variables, begin, end = list(variables), source_offset(call), end_offset(call)
    declared = "".join([*(f"{variable.declared}; " for variable in (*own, *variables)), prototypes])
    started = "".join(f"{variable.name} = {variable.value}, " for variable in variables if variable.value is not None)
    asserts = "".join(f', __CPROVER_assert({condition}, "{failure}")' for condition, failure in asserted)
    opening, closing = f"({started}{kept}(", f"){asserts}{given})"
    if any(node["kind"] == COMPOUND_LITERAL for node in nodes(call)):
        return Wrap(begin, end, opening, closing), (declared_in(block, declared),)
    return Wrap(begin, end, f"({{ {declared}{opening}", f"{closing}; }})"), ()


def refuse_outliving_temporaries(root: dict, text: str) -> None:
    headers = (part for node in nodes(root) if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS for part in _repeated_header(node))
    for node in (node for header in headers for node in nodes(header, _inside_the_block)):
        if _keeps_a_literal(node):
            raise RefusedCode(KEPT_BY_A_CONDITION.format(code=shown_code(text, node)), source_offset(node))
    loaded = (children(node)[0] for node in nodes(root) if node.get("castKind") == LOAD)
    read_at_once = {id(part) for place in loaded for part in parts_of_the_object(place)}
    for node in nodes(root):
        if node.get("castKind") == ARRAY_DECAY and children(node)[0].get("valueCategory") == TEMPORARY and id(node) not in read_at_once:
            raise RefusedCode(OUTLIVES_ITS_EXPRESSION.format(code=shown_code(text, node)), source_offset(node))
