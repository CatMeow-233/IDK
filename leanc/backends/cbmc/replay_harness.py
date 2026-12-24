from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field
from operator import itemgetter

from leanc.backends.cbmc.replay_inputs import InputSites, Place
from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import CALL, COMPOUND_ASSIGNMENT, PARENTHESES, REFERENCE, inner, nodes
from leanc.rules.clang_tree import RefusedCode, parsed_tree
from leanc.rules.preprocessor import origin_lines

__all__ = ["ReplayHarness", "declared_for_replay", "read_harness"]

RUNTIME_DECLARATIONS = (
    "void __CPROVER_assume(_Bool); void __CPROVER_assert(_Bool, const char *); "
    "void leanc_replay_input(unsigned, void *, unsigned long);\n"
)
ENTRY_POINT = "main"
INPUT_FUNCTION_RE = re.compile(r"(?:nondet_|__VERIFIER_nondet_)\w+")
CALLED_BEFORE_MAIN = frozenset(
    {
        "malloc", "calloc", "realloc", "free", "atexit", "dl_iterate_phdr", "dlsym", "getauxval", "getrlimit", "pthread_getspecific",
        "pthread_key_create", "pthread_setspecific", "setrlimit", "sigaltstack", "sysconf",
    }
)
DEFINED_FOR_ITSELF = "the harness defines {}(), which AddressSanitizer calls before main() or the replay calls around the harness"
NO_PARAMETERS = ("(void)", "()")
VOID_RESULT = "void ("
DECLARATIONS = "DeclStmt"
ASSIGNS = "="
IN_MEMORY = ("auto", None)
NOT_AUTOMATIC = ("static", "extern")


@dataclass(frozen=True)
class ReplayHarness:
    text: str
    sites: InputSites


def declared_for_replay(harness_text: str) -> str:
    return RUNTIME_DECLARATIONS + harness_text


def _without_parentheses(node: dict) -> dict:
    while node["kind"] == PARENTHESES:
        node = inner(node)[0]
    return node


def _called_function(call: dict) -> str | None:
    if call["kind"] != CALL:
        return None
    named = next((node for node in nodes(inner(call)[0]) if node["kind"] == REFERENCE), None)
    return None if named is None else named["referencedDecl"]["name"]


def _holds_a_call(node: dict) -> bool:
    return any(part["kind"] == CALL for part in nodes(node))


@dataclass
class _Harness:
    text: bytes
    functions: dict[str, int] = field(default_factory=dict)
    variables: dict[Place, int | None] = field(default_factory=dict)
    assigned: dict[Place, str] = field(default_factory=dict)
    insertions: list[tuple[int, str]] = field(default_factory=list)
    in_order: bool = True

    def __post_init__(self) -> None:
        self.origins = origin_lines(self.text.decode("utf-8"))
        self.line_ends = [found.start() for found in re.finditer(b"\n", self.text)]

    def place(self, offset: int, name: str) -> Place:
        origin = self.origins[bisect.bisect_left(self.line_ends, offset)]
        if origin is None:
            raise RefusedCode(f"no source line is known for {name}")
        return Place(origin.file, origin.line, name)

    def next_identifier(self) -> int:
        return 1 + len(self.functions) + len(self.variables)

    def read_functions(self, functions: list[dict]) -> None:
        with_body: set[str] = set()
        inputs: dict[str, str] = {}
        for node in functions:
            if node["name"] == ENTRY_POINT and not node["type"]["qualType"].endswith(NO_PARAMETERS):
                raise RefusedCode("the harness main() takes parameters, whose values CBMC chooses")
            has_body = any(child["kind"] == FUNCTION_BODY_KIND for child in inner(node))
            if has_body and node["name"] in CALLED_BEFORE_MAIN:
                raise RefusedCode(DEFINED_FOR_ITSELF.format(node["name"]))
            if INPUT_FUNCTION_RE.fullmatch(node["name"]):
                inputs[node["name"]] = node["type"]["qualType"]
                if has_body:
                    with_body.add(node["name"])
        for name, spelled in inputs.items():
            if name not in with_body and spelled.endswith(NO_PARAMETERS) and not spelled.startswith(VOID_RESULT):
                self.functions[name] = self.next_identifier()

    def read_declarations(self, statement: dict, in_block: bool) -> None:
        for variable in inner(statement):
            if variable["kind"] != VAR_DECL or "init" in variable or variable.get("storageClass") in NOT_AUTOMATIC:
                continue
            name = variable["name"]
            place = self.place(variable["loc"]["offset"], name)
            if place in self.variables or not in_block or variable.get("storageClass") not in IN_MEMORY:
                self.variables[place] = None
                continue
            self.variables[place] = identifier = self.next_identifier()
            filled = f" leanc_replay_input({identifier}, (void *)&{name}, sizeof {name});"
            self.insertions.append((statement["range"]["end"]["offset"] + 1, filled))

    def read_assignment(self, node: dict) -> None:
        sides = inner(node)
        target, function = _without_parentheses(sides[0]), _called_function(_without_parentheses(sides[1]))
        if target["kind"] == REFERENCE and function in self.functions:
            self.assigned[self.place(target["range"]["begin"]["offset"], target["referencedDecl"]["name"])] = function

    def read(self, root: dict) -> None:
        functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
        self.read_functions(functions)
        for node in (found for function in functions for found in nodes(function)):
            for statement in inner(node):
                if statement["kind"] == DECLARATIONS:
                    self.read_declarations(statement, in_block=node["kind"] == FUNCTION_BODY_KIND)
            assigns = node.get("opcode") == ASSIGNS
            if assigns:
                self.read_assignment(node)
            if assigns or node["kind"] == COMPOUND_ASSIGNMENT:
                self.in_order = self.in_order and not all(_holds_a_call(side) for side in inner(node))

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
    root = parsed_tree(syntax_tree)
    try:
        harness.read(root)
    except (KeyError, IndexError, TypeError) as unreadable:
        raise RefusedCode(f"clang's syntax tree of the harness cannot be read ({unreadable!r})") from unreadable
    return ReplayHarness(harness.replayed_text(), InputSites(harness.functions, harness.variables, harness.assigned, harness.in_order))
