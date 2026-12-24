from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import ARRAY_DECAY, LOAD, is_automatic, parts_of_the_object, taken_addresses, variables
from leanc.rules.clang_tree import RefusedCode, Wrap, children, end_offset, nodes, shown_code, source_offset

__all__ = ["COMPUTED_JUMP", "HOP_PREFIX", "JUMP_OUT_OF_A_DECLARATION", "OUTLIVES_ITS_EXPRESSION", "block_ends", "refuse_outliving_temporaries"]

LABEL, GOTO, COMPUTED_GOTO = "LabelStmt", "GotoStmt", "IndirectGotoStmt"
DECLARATION, FOR, IF, DO = "DeclStmt", "ForStmt", "IfStmt", "DoStmt"
STATEMENTS_THAT_ARE_BLOCKS = frozenset({IF, DO, FOR, "WhileStmt", "SwitchStmt"})
COMPOUND_LITERAL = "CompoundLiteralExpr"
TEMPORARY = "prvalue"
HOP_PREFIX = "lean_c_hop"
OUTLIVES_ITS_EXPRESSION = (
    "`{code}` points into a value that a function returned: the value ends with the full expression, but CBMC keeps it to the end of the "
    "block and reports no use after that; store the returned value in a variable first"
)
COMPUTED_JUMP = (
    "a computed goto leaves a block that declares {names}: CBMC does not end the variable there and reports no use of a pointer to it "
    "after the jump; declare the variable in the outermost block of the function or use a plain goto"
)
JUMP_OUT_OF_A_DECLARATION = (
    "`{code}` jumps out of a declaration: CBMC does not end the variables of the blocks it leaves; write the jump as a statement of its own"
)

_SEMICOLON_RE = re.compile(rb"\s*+;")

Path = tuple[dict, ...]


@dataclass
class _Function:
    labels: dict[str, Path] = field(default_factory=dict)
    jumps: list[Path] = field(default_factory=list)
    pointed_to: set[str] = field(default_factory=set)


def _paths(root: dict) -> Iterator[Path]:
    pending: list[Path] = [(root,)]
    while pending:
        path = pending.pop()
        yield path
        pending.extend((*path, child) for child in reversed(children(path[-1])))


def _read_function(function: dict) -> _Function:
    found = _Function()
    if not any(node["kind"] in (GOTO, COMPUTED_GOTO) for node in nodes(function)):
        return found
    for path in _paths(function):
        if path[-1]["kind"] == LABEL:
            found.labels[path[-1]["declId"]] = path
        elif path[-1]["kind"] in (GOTO, COMPUTED_GOTO):
            found.jumps.append(path)
    found.pointed_to = {declared["id"] for taken in taken_addresses(function) for declared in variables(children(taken)[0])}
    return found


def _declared_in(block: dict) -> list[dict]:
    if block["kind"] not in (FUNCTION_BODY_KIND, FOR):
        return []
    statements = [child for child in children(block) if child["kind"] == DECLARATION]
    return [declared for statement in statements for declared in children(statement) if declared["kind"] == VAR_DECL]


def _left_variables(function: _Function, jump: Path, blocks: Path) -> list[str]:
    declared = (variable for block in blocks for variable in _declared_in(block))
    return [
        variable["name"]
        for variable in declared
        if variable["id"] in function.pointed_to and is_automatic(variable) and source_offset(variable) < source_offset(jump[-1])
    ]


def _shared_depth(jump: Path, label: Path) -> int:
    return next((depth for depth, pair in enumerate(zip(jump, label)) if pair[0] is not pair[1]), min(len(jump), len(label)))


def _statement_end(statement: dict, data: bytes) -> int:
    end = end_offset(statement)
    semicolon = _SEMICOLON_RE.match(data, end)
    return end if semicolon is None else semicolon.end()


def _statement_left(jump: Path, shared: int) -> dict:
    around = max(depth for depth in range(shared) if jump[depth]["kind"] == FUNCTION_BODY_KIND)
    return jump[around + 1]


def _blocks_left_by_jumps(function: _Function, text: str, first: int) -> list[Wrap]:
    data = text.encode("utf-8")
    hops: defaultdict[int, dict[str, str]] = defaultdict(dict)
    statements: dict[int, dict] = {}
    wraps: list[Wrap] = []
    for jump in function.jumps:
        goto = jump[-1]
        if goto["kind"] == COMPUTED_GOTO:
            left = _left_variables(function, jump, jump[2:])
            if left:
                raise RefusedCode(COMPUTED_JUMP.format(names=", ".join(left)), source_offset(goto))
            continue
        label = function.labels[goto["targetLabelDeclId"]]
        shared = _shared_depth(jump, label)
        is_back_to_an_enclosing_block = shared >= len(label) - 1 and source_offset(label[-1]) < source_offset(goto)
        if is_back_to_an_enclosing_block or not _left_variables(function, jump, jump[shared:]):
            continue
        statement = _statement_left(jump, shared)
        if statement["kind"] == DECLARATION:
            raise RefusedCode(JUMP_OUT_OF_A_DECLARATION.format(code=shown_code(text, goto)), source_offset(goto))
        place = source_offset(statement)
        statements[place] = statement
        prefix = f"{HOP_PREFIX}_{first + list(statements).index(place)}_"
        name_begin = source_offset(goto, "end")
        name = data[name_begin : end_offset(goto)].decode("ascii")
        hops[place][name] = f"{prefix}{name}: goto {name};"
        wraps.append(Wrap(name_begin, name_begin, prefix, ""))
    for place, statement in statements.items():
        wraps.append(Wrap(place, _statement_end(statement, data), "{ ", f" }} if (0) {{ {' '.join(hops[place].values())} }}"))
    return wraps


def _inside_the_block(node: dict) -> list[dict]:
    return [] if node["kind"] == FUNCTION_BODY_KIND else children(node)


def _holds_a_literal(node: dict) -> bool:
    return any(part["kind"] == COMPOUND_LITERAL for part in nodes(node, _inside_the_block))


def _unmarked_blocks(statement: dict) -> Iterator[dict]:
    parts = children(statement)
    first, last = {IF: (1, len(parts)), DO: (0, 1)}.get(statement["kind"], (len(parts) - 1, len(parts)))
    if any(map(_holds_a_literal, (*parts[:first], *parts[last:]))):
        yield statement
    yield from filter(_holds_a_literal, parts[first:last])


def block_ends(root: dict, text: str) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    functions = [node for node in children(root) if node["kind"] == FUNCTION_DECL]
    wraps: list[Wrap] = []
    for function in functions:
        wraps += _blocks_left_by_jumps(_read_function(function), text, len(wraps))
    if wraps and HOP_PREFIX in text:
        raise RefusedCode(f"the text holds the name {HOP_PREFIX}, which Lean C uses for labels")
    literals = {
        source_offset(block): block
        for node in nodes(root)
        if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS
        for block in _unmarked_blocks(node)
    }
    return (*wraps, *(Wrap(place, _statement_end(block, data), "{ ", " }") for place, block in literals.items()))


def refuse_outliving_temporaries(root: dict, text: str) -> None:
    loaded = (children(node)[0] for node in nodes(root) if node.get("castKind") == LOAD)
    read_at_once = {id(part) for place in loaded for part in parts_of_the_object(place)}
    for node in nodes(root):
        if node.get("castKind") == ARRAY_DECAY and children(node)[0].get("valueCategory") == TEMPORARY and id(node) not in read_at_once:
            raise RefusedCode(OUTLIVES_ITS_EXPRESSION.format(code=shown_code(text, node)), source_offset(node))
