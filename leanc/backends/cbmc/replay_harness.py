from __future__ import annotations

import bisect
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from leanc.backends.cbmc.replay_inputs import InputSites, Place
from leanc.backends.cbmc.vacuity_divergence import REACH_VERIFY_EXPANSION, ReachSite
from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.address_values import POINTER_TO_INTEGER
from leanc.rules.clang_nodes import CALL, COMPOUND_ASSIGNMENT, PARAMETER_DECL, REFERENCE, called_function, inner, nodes, without_parentheses
from leanc.rules.clang_tree import RefusedCode, Wrap, parsed_tree, without_casts, wrapped
from leanc.rules.failing_ends import failing_ends
from leanc.rules.harness_assumptions import ASSUME_BUILTINS
from leanc.rules.harness_looks import (
    LOOK_DECLARATIONS, PROBE_REACHED, Look, NamedTypes, input_noted, looks_in_the_harness, number_type, types_named_in,
)
from leanc.rules.pointer_checks import variables_that_start_arbitrary
from leanc.rules.preprocessor import Origin, origin_lines
from leanc.rules.writable_literals import constant_variables

__all__ = ["ReplayHarness", "declared_for_replay", "probes_marked_in", "read_harness"]

BLOCKS_OF_THE_HARNESS = "".join(f"#pragma redefine_extname {name} leanc_harness_{name}\n" for name in ("malloc", "calloc", "realloc"))
RUNTIME_DECLARATIONS = BLOCKS_OF_THE_HARNESS + (
    "void __CPROVER_assume(_Bool); void __CPROVER_assert(_Bool, const char *); "
    f"void leanc_replay_input(unsigned, void *, unsigned long); void {PROBE_REACHED}(unsigned); "
    f"{LOOK_DECLARATIONS}\n"
)
PROBE_MARK = f"{PROBE_REACHED}({{}})"
MOST_MARKED_PLACES = 64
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
TO_VOID = "ToVoid"
READS_ITS_ARGUMENTS = "the harness main() reads its parameters, whose values CBMC chooses"
VOID_RESULT = "void ("
DECLARATIONS = "DeclStmt"
ASSIGNS = "="
IN_MEMORY = ("auto", None)
NOT_AUTOMATIC = ("static", "extern")


@dataclass(frozen=True)
class ReplayHarness:
    text: str
    sites: InputSites
    looks: tuple[Look, ...] = ()
    types: NamedTypes = NamedTypes()
    input_types: Mapping[int, str] = field(default_factory=dict)
    assumes_an_address: bool = False
    parameters_of_main: int = 0


def _numbered(sites: Sequence[ReachSite]) -> dict[Origin, int]:
    places = dict.fromkeys(site.origin for site in sites if site.origin is not None)
    return {place: number for number, place in enumerate(places) if number < MOST_MARKED_PLACES}


def declared_for_replay(harness_text: str, sites: Sequence[ReachSite] = ()) -> str:
    places = _numbered(sites)
    marked = (
        line.replace(REACH_VERIFY_EXPANSION, f"({PROBE_MARK.format(places[origin])})") if origin in places else line
        for line, origin in zip(harness_text.split("\n"), origin_lines(harness_text))
    )
    return RUNTIME_DECLARATIONS + "\n".join(marked)


def probes_marked_in(text: str, sites: Sequence[ReachSite]) -> dict[Origin, int]:
    return {place: number for place, number in _numbered(sites).items() if PROBE_MARK.format(number) in text}


def _holds_a_call(node: dict) -> bool:
    return any(part["kind"] == CALL for part in nodes(node))


def _assumes_an_address(node: dict) -> bool:
    return node["kind"] == CALL and called_function(node) in ASSUME_BUILTINS and any(part.get("castKind") == POINTER_TO_INTEGER for part in nodes(node))


def _reads_a_parameter(function: dict) -> bool:
    parameters = {node["id"] for node in inner(function) if node["kind"] == PARAMETER_DECL}
    unread = {id(without_casts(node)) for node in nodes(function) if node.get("castKind") == TO_VOID}
    return any(node["kind"] == REFERENCE and node["referencedDecl"]["id"] in parameters and id(node) not in unread for node in nodes(function))


def _names_an_open_static_object(root: dict) -> bool:
    beside_the_functions = {node["id"] for node in inner(root)}
    variables = (node for node in nodes(root) if node["kind"] == VAR_DECL)
    static = {node["id"] for node in variables if node["id"] in beside_the_functions or node.get("storageClass") in NOT_AUTOMATIC}
    open_ones = static - constant_variables(root)
    return any(node["kind"] == REFERENCE and node["referencedDecl"]["id"] in open_ones for node in nodes(root))


@dataclass
class _Harness:
    text: bytes
    functions: dict[str, int] = field(default_factory=dict)
    variables: dict[Place, int | None] = field(default_factory=dict)
    assigned: dict[Place, str] = field(default_factory=dict)
    valued_twice: set[Place] = field(default_factory=set)
    insertions: list[Wrap] = field(default_factory=list)
    looks: tuple[Look, ...] = ()
    types: NamedTypes = NamedTypes()
    input_types: dict[int, str] = field(default_factory=dict)
    in_order: bool = True
    assumes_an_address: bool = False
    parameters_of_main: int = 0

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
            if node["name"] == ENTRY_POINT:
                self.parameters_of_main = sum(part["kind"] == PARAMETER_DECL for part in inner(node))
                if _reads_a_parameter(node):
                    raise RefusedCode(READS_ITS_ARGUMENTS)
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
        filled = ""
        for variable in inner(statement):
            if variable["kind"] != VAR_DECL or "init" in variable or variable.get("storageClass") in NOT_AUTOMATIC:
                continue
            name = variable["name"]
            place = self.place(variable["loc"]["offset"], name)
            if place in self.variables or not in_block or variable.get("storageClass") not in IN_MEMORY:
                self.variables[place] = None
                continue
            self.variables[place] = identifier = self.next_identifier()
            filled += f" leanc_replay_input({identifier}, (void *)&{name}, sizeof {name});"
        behind = statement["range"]["end"]["offset"] + 1
        self.insertions += [Wrap(behind, behind, "", filled)] if filled else []

    def read_assignment(self, node: dict) -> None:
        sides = inner(node)
        target, value = map(without_parentheses, sides)
        function = called_function(value) if value["kind"] == CALL else None
        if target["kind"] == REFERENCE and function in self.functions:
            self.assigned[self.place(target["range"]["begin"]["offset"], target["referencedDecl"]["name"])] = function

    def read(self, root: dict) -> None:
        functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
        self.read_functions(functions)
        self.valued_twice = {self.place(variable["loc"]["offset"], variable["name"]) for _, variable in variables_that_start_arbitrary(root)}
        for node in (found for function in functions for found in nodes(function)):
            for statement in inner(node):
                if statement["kind"] == DECLARATIONS:
                    self.read_declarations(statement, in_block=node["kind"] == FUNCTION_BODY_KIND)
            if node["kind"] == CALL and called_function(node) in self.functions and (returned := number_type(node)):
                self.input_types[self.functions[called_function(node)]] = returned
            self.assumes_an_address = self.assumes_an_address or _assumes_an_address(node)
            assigns = node.get("opcode") == ASSIGNS
            if assigns:
                self.read_assignment(node)
            if assigns or node["kind"] == COMPOUND_ASSIGNMENT:
                self.in_order = self.in_order and not all(_holds_a_call(side) for side in inner(node))
        self.insertions[:0] = failing_ends(root)
        self.types = types_named_in(root)
        self.looks = tuple(looks_in_the_harness(inner(root), self.text.decode("utf-8"), self.types))

    def replayed_text(self) -> str:
        definitions = "".join(
            f"\n__typeof__({name}()) {name}(void) {{ __typeof__({name}()) value; "
            f"leanc_replay_input({identifier}, (void *)&value, sizeof value); {input_noted(identifier, self.input_types.get(identifier))}return value; }}"
            for name, identifier in self.functions.items()
        )
        looks = (look.wrap(number) for number, look in enumerate(self.looks))
        return wrapped(self.text.decode("utf-8"), (*self.insertions, *looks)) + definitions + "\n"


def read_harness(text: str, syntax_tree: str, *, static_objects_are_open: bool = False) -> ReplayHarness:
    harness = _Harness(text.encode("utf-8"))
    root = parsed_tree(syntax_tree)
    try:
        harness.read(root)
        starts_as_built = not (static_objects_are_open and _names_an_open_static_object(root))
    except (KeyError, IndexError, TypeError) as unreadable:
        raise RefusedCode(f"clang's syntax tree of the harness cannot be read ({unreadable!r})") from unreadable
    sites = InputSites(
        harness.functions, harness.variables, harness.assigned, harness.in_order, starts_as_built, frozenset(harness.valued_twice)
    )
    return ReplayHarness(
        harness.replayed_text(), sites, harness.looks, harness.types, harness.input_types, harness.assumes_an_address, harness.parameters_of_main
    )
