from __future__ import annotations

import bisect
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from operator import itemgetter

from leanc.backends.cbmc.replay_inputs import InputSites, Place
from leanc.rules.preprocessor import origin_lines

__all__ = ["HarnessReadError", "ReplayHarness", "declared_for_replay", "read_harness"]

RUNTIME_DECLARATIONS = (
    "void __CPROVER_assume(_Bool); void __CPROVER_assert(_Bool, const char *); "
    "void leanc_replay_input(unsigned, void *, unsigned long);\n"
)
ENTRY_POINT = "main"
INPUT_FUNCTION_RE = re.compile(r"(?:nondet_|__VERIFIER_nondet_)\w+")
NO_PARAMETERS = ("(void)", "()")
VOID_RESULT = "void ("
FUNCTION, VARIABLE, BODY, DECLARATIONS = "FunctionDecl", "VarDecl", "CompoundStmt", "DeclStmt"
ASSIGNMENT, CALL, PARENTHESES, NAME = "BinaryOperator", "CallExpr", "ParenExpr", "DeclRefExpr"
IN_MEMORY = ("auto", None)
NOT_AUTOMATIC = ("static", "extern")


class HarnessReadError(ValueError):
    pass


@dataclass(frozen=True)
class ReplayHarness:
    text: str
    sites: InputSites


def declared_for_replay(harness_text: str) -> str:
    return RUNTIME_DECLARATIONS + harness_text


def _children(node: dict) -> list[dict]:
    return [child for child in node.get("inner") or [] if isinstance(child, dict) and child.get("kind")]


def _nodes(root: dict) -> Iterator[tuple[dict, str | None]]:
    pending: list[tuple[dict, str | None]] = [(root, None)]
    while pending:
        node, parent = pending.pop()
        yield node, parent
        pending.extend((child, node["kind"]) for child in reversed(_children(node)))


def _without_parentheses(node: dict) -> dict:
    while node["kind"] == PARENTHESES:
        node = _children(node)[0]
    return node


def _called_function(call: dict) -> str | None:
    if call["kind"] != CALL:
        return None
    named = next((node for node, _ in _nodes(_children(call)[0]) if node["kind"] == NAME), None)
    return None if named is None else named["referencedDecl"]["name"]


@dataclass
class _Harness:
    text: bytes
    functions: dict[str, int] = field(default_factory=dict)
    variables: dict[Place, int | None] = field(default_factory=dict)
    assigned: dict[Place, str] = field(default_factory=dict)
    insertions: list[tuple[int, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.origins = origin_lines(self.text.decode("utf-8"))
        self.line_ends = [found.start() for found in re.finditer(b"\n", self.text)]

    def place(self, offset: int, name: str) -> Place:
        origin = self.origins[bisect.bisect_left(self.line_ends, offset)]
        if origin is None:
            raise HarnessReadError(f"no source line is known for {name}")
        return Place(origin.file, origin.line, name)

    def next_identifier(self) -> int:
        return 1 + len(self.functions) + len(self.variables)

    def read_functions(self, functions: list[dict]) -> None:
        with_body: set[str] = set()
        inputs: dict[str, str] = {}
        for node in functions:
            if node["name"] == ENTRY_POINT and not node["type"]["qualType"].endswith(NO_PARAMETERS):
                raise HarnessReadError("the harness main() takes parameters, whose values CBMC chooses")
            if INPUT_FUNCTION_RE.fullmatch(node["name"]):
                inputs[node["name"]] = node["type"]["qualType"]
                if any(child["kind"] == BODY for child in _children(node)):
                    with_body.add(node["name"])
        for name, spelled in inputs.items():
            if name not in with_body and spelled.endswith(NO_PARAMETERS) and not spelled.startswith(VOID_RESULT):
                self.functions[name] = self.next_identifier()

    def read_declarations(self, statement: dict, parent: str | None) -> None:
        for variable in _children(statement):
            if variable["kind"] != VARIABLE or "init" in variable or variable.get("storageClass") in NOT_AUTOMATIC:
                continue
            name = variable["name"]
            place = self.place(variable["loc"]["offset"], name)
            if place in self.variables or parent != BODY or variable.get("storageClass") not in IN_MEMORY:
                self.variables[place] = None
                continue
            self.variables[place] = identifier = self.next_identifier()
            filled = f" leanc_replay_input({identifier}, (void *)&{name}, sizeof {name});"
            self.insertions.append((statement["range"]["end"]["offset"] + 1, filled))

    def read_assignment(self, node: dict) -> None:
        target, value = (_without_parentheses(child) for child in _children(node))
        function = _called_function(value)
        if target["kind"] == NAME and function in self.functions:
            self.assigned[self.place(target["range"]["begin"]["offset"], target["referencedDecl"]["name"])] = function

    def read(self, root: dict) -> None:
        functions = [node for node in _children(root) if node["kind"] == FUNCTION]
        self.read_functions(functions)
        for node, parent in (found for function in functions for found in _nodes(function)):
            if node["kind"] == DECLARATIONS:
                self.read_declarations(node, parent)
            elif node["kind"] == ASSIGNMENT and node["opcode"] == "=":
                self.read_assignment(node)

    def replayed_text(self) -> str:
        pieces: list[bytes] = []
        start = 0
        for offset, inserted in sorted(self.insertions, key=itemgetter(0)):
            pieces += [self.text[start:offset], inserted.encode("utf-8")]
            start = offset
        definitions = "".join(
            f"\n__typeof__({name}()) {name}(void) {{ __typeof__({name}()) value; "
            f"leanc_replay_input({identifier}, (void *)&value, sizeof value); return value; }}"
            for name, identifier in self.functions.items()
        )
        return b"".join([*pieces, self.text[start:]]).decode("utf-8") + definitions + "\n"


def read_harness(text: str, syntax_tree: str) -> ReplayHarness:
    harness = _Harness(text.encode("utf-8"))
    try:
        harness.read(json.loads(syntax_tree))
    except (json.JSONDecodeError, RecursionError, KeyError, IndexError, TypeError) as unreadable:
        raise HarnessReadError(f"clang's syntax tree of the harness cannot be read ({unreadable!r})") from unreadable
    return ReplayHarness(harness.replayed_text(), InputSites(harness.functions, harness.variables, harness.assigned))
