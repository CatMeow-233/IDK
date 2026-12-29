from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from enum import Enum
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, REFERENCE, UNARY_OPERATOR, Unit, called_function, inner
from leanc.rules.clang_tree import ATTRIBUTE_SUFFIX, ENUM_DECL, without_casts
from leanc.rules.pointer_sources import is_a_pointer

__all__ = [
    "ATOMIC_ACCESS", "ATOMIC_ACCESSES", "ATTRIBUTES", "CONVERSIONS", "LIBRARY", "NODES", "OPERATORS", "HeldBy", "Library", "Result", "Writes", "has_an_unknown_form",
    "library_function",
]

ATOMIC_ACCESS, PACKED, POINTER = "AtomicExpr", "PackedAttr", "*"


class HeldBy(Enum):
    ITS_DECLARATION = "it declares a name or describes a type"
    ITS_PARTS = "it runs its parts, and each of them is judged itself"
    ITS_OWN_OBJECT = "it gives a value to an object of its own, as large as its type"
    NO_STORE = "it computes a value and stores nothing"
    ITS_PLACE = "it names a variable, a member, an element with a check, or the place that a pointer was made for"
    ITS_NAME = "the table of the library functions says what the name writes"
    A_FAILED_ASSERTION = "an assertion that always fails stands in front of a statement that may write"


class Writes(Enum):
    ONE_ELEMENT = "one object of the type that the pointer names, with a check of the array"
    ONE_UNCHECKED_ELEMENT = "one object of the type that the pointer names, without a check of the array"
    A_TEXT = "characters up to a length, with a check of the array"
    BYTES = "as many bytes as the length says, with a check of the array and of the pointer that they may end in"


class Result(Enum):
    NO_PLACE_OF_THE_PROGRAM = "a number, or a pointer to an object of the library"
    ITS_ARGUMENT = "the first argument"
    INSIDE_ITS_ARGUMENT = "a character behind the first argument"
    A_NEW_BLOCK = "a block that no other pointer names"
    A_MOVED_BLOCK = "the first argument, or a new block with its bytes"


class Library(NamedTuple):
    writes: Mapping[int, Writes] = {}
    result: Result = Result.NO_PLACE_OF_THE_PROGRAM
    copied_from: int | None = None
    length: int | None = None
    keeps_a_place_of: int | None = None

    @property
    def parameters(self) -> int:
        return 1 + max((at for at in (*self.writes, self.copied_from, self.length, self.keeps_a_place_of) if at is not None), default=-1)


def _table(entries: Mapping[HeldBy, str]) -> dict[str, HeldBy]:
    return {name: held for held, names in entries.items() for name in names.split()}


NODES = _table({
    HeldBy.ITS_DECLARATION: (
        "FunctionDecl ParmVarDecl FieldDecl IndirectFieldDecl RecordDecl EnumDecl EnumConstantDecl TypedefDecl StaticAssertDecl EmptyDecl LabelDecl "
        "BuiltinType PointerType ElaboratedType RecordType EnumType TypedefType ParenType QualType FunctionProtoType FunctionNoProtoType ConstantArrayType "
        "IncompleteArrayType VariableArrayType DecayedType AttributedType ComplexType VectorType ExtVectorType TypeOfExprType TypeOfType"
    ),
    HeldBy.ITS_PARTS: (
        "CompoundStmt DeclStmt NullStmt IfStmt WhileStmt DoStmt ForStmt SwitchStmt CaseStmt DefaultStmt BreakStmt ContinueStmt GotoStmt LabelStmt AttributedStmt "
        "ReturnStmt ParenExpr ConstantExpr OpaqueValueExpr StmtExpr ConditionalOperator BinaryConditionalOperator GenericSelectionExpr ChooseExpr"
    ),
    HeldBy.ITS_OWN_OBJECT: "VarDecl CompoundLiteralExpr InitListExpr ImplicitValueInitExpr",
    HeldBy.NO_STORE: (
        "IntegerLiteral CharacterLiteral FloatingLiteral ImaginaryLiteral StringLiteral PredefinedExpr UnaryExprOrTypeTraitExpr OffsetOfExpr TypeTraitExpr "
        "ImplicitCastExpr CStyleCastExpr VAArgExpr"
    ),
    HeldBy.ITS_PLACE: "DeclRefExpr MemberExpr ArraySubscriptExpr UnaryOperator BinaryOperator CompoundAssignOperator",
    HeldBy.ITS_NAME: "CallExpr AtomicExpr",
    HeldBy.A_FAILED_ASSERTION: "GCCAsmStmt",
})
CONVERSIONS = _table({
    HeldBy.NO_STORE: (
        "NoOp ToVoid LValueToRValue ArrayToPointerDecay FunctionToPointerDecay BuiltinFnToFnPtr NullToPointer IntegralCast IntegralToBoolean IntegralToFloating "
        "FloatingToIntegral FloatingToBoolean FloatingCast PointerToBoolean PointerToIntegral FloatingRealToComplex "
        "FloatingComplexToReal FloatingComplexToBoolean FloatingComplexCast FloatingComplexToIntegralComplex IntegralRealToComplex IntegralComplexToReal "
        "IntegralComplexToBoolean IntegralComplexCast IntegralComplexToFloatingComplex VectorSplat"
    ),
    HeldBy.ITS_PLACE: "BitCast IntegralToPointer",
})
OPERATORS = {
    UNARY_OPERATOR: _table({HeldBy.ITS_PLACE: "& * ++ --", HeldBy.NO_STORE: "+ - ~ ! __real __imag __extension__"}),
    COMPOUND_ASSIGNMENT: _table({HeldBy.ITS_PLACE: "+= -= *= /= %= &= |= ^= <<= >>="}),
    BINARY_OPERATOR: _table({
        HeldBy.ITS_PLACE: "=", HeldBy.ITS_PARTS: ", && ||", HeldBy.NO_STORE: "+ - * / % << >> < > <= >= == != & ^ |",
    }),
}
ATTRIBUTES = frozenset(
    "AlignedAttr AllocAlignAttr AllocSizeAttr AlwaysInlineAttr AnnotateAttr AsmLabelAttr AssumeAlignedAttr AvailabilityAttr AvailableOnlyInDefaultEvalMethodAttr "
    "BuiltinAttr C11NoReturnAttr ColdAttr CommonAttr ConstAttr ConstructorAttr DeprecatedAttr DestructorAttr DiagnoseIfAttr DisableTailCallsAttr ErrorAttr "
    "FallThroughAttr FlattenAttr FormatArgAttr FormatAttr GNUInlineAttr HotAttr InternalLinkageAttr LeafAttr LoopHintAttr MaxFieldAlignmentAttr MayAliasAttr "
    "MinSizeAttr ModeAttr NoBuiltinAttr NoCommonAttr NoInlineAttr NoInstrumentFunctionAttr NoSanitizeAttr NoStackProtectorAttr NoThrowAttr NonNullAttr "
    "OptimizeNoneAttr PackedAttr PassObjectSizeAttr PureAttr RestrictAttr ReturnsNonNullAttr ReturnsTwiceAttr SectionAttr SentinelAttr TargetAttr "
    "UnavailableAttr UnusedAttr UsedAttr VisibilityAttr WarnUnusedResultAttr WeakAttr".split()
)
OPERATIONS = ("add", "sub", "and", "or", "xor", "nand")
ATOMIC_ACCESSES = frozenset(
    f"__atomic_{name}"
    for name in (
        *("load", "load_n", "store", "store_n", "exchange", "exchange_n", "compare_exchange", "compare_exchange_n"),
        *(name for operation in OPERATIONS for name in (f"fetch_{operation}", f"{operation}_fetch")),
    )
)
LOCKED_ACCESSES = tuple(
    f"__sync_{name}{size}"
    for name in (
        *("bool_compare_and_swap", "val_compare_and_swap", "lock_test_and_set", "lock_release"),
        *(name for operation in OPERATIONS for name in (f"fetch_and_{operation}", f"{operation}_and_fetch")),
    )
    for size in ("_1", "_2", "_4", "_8")
)
OVERFLOW_CHECKS = tuple(
    f"__builtin_{kind}_overflow" for name in ("add", "sub", "mul") for kind in (name, *(f"{sign}{name}{size}" for sign in ("s", "u") for size in ("", "l", "ll")))
)
_BYTES, _TEXT = {0: Writes.BYTES}, {0: Writes.A_TEXT}
LIBRARY: dict[str, Library] = {
    **dict.fromkeys(("memcpy", "memmove"), Library(_BYTES, Result.ITS_ARGUMENT, copied_from=1, length=2)),
    **dict.fromkeys(("memset", "__builtin_memset"), Library(_BYTES, Result.ITS_ARGUMENT, length=2)),
    "bzero": Library(_BYTES, length=1),
    **dict.fromkeys(("strcpy", "strcat", "strncpy", "strncat"), Library(_TEXT, Result.ITS_ARGUMENT)),
    **dict.fromkeys(("sprintf", "snprintf"), Library(_TEXT)),
    **dict.fromkeys(("strchr", "strrchr"), Library(result=Result.INSIDE_ITS_ARGUMENT)),
    **dict.fromkeys(
        (f"{prefix}{name}" for prefix in ("", "__isoc23_") for name in ("strtol", "strtoll", "strtoul", "strtoull", "strtoimax", "strtoumax")),
        Library({1: Writes.ONE_ELEMENT}, keeps_a_place_of=0),
    ),
    **dict.fromkeys(("strtod", "strtof", "strtold"), Library({1: Writes.ONE_ELEMENT}, keeps_a_place_of=0)),
    **dict.fromkeys(("malloc", "calloc"), Library(result=Result.A_NEW_BLOCK)),
    "realloc": Library(result=Result.A_MOVED_BLOCK),
    **dict.fromkeys(("time", "__atomic_clear", "__atomic_test_and_set", *LOCKED_ACCESSES), Library({0: Writes.ONE_ELEMENT})),
    **dict.fromkeys(("__builtin_va_start", "__builtin_va_end", "__builtin_va_copy"), Library({0: Writes.ONE_UNCHECKED_ELEMENT})),
    **dict.fromkeys(OVERFLOW_CHECKS, Library({2: Writes.ONE_UNCHECKED_ELEMENT})),
    **dict.fromkeys(
        (
            "free strlen strcmp strncmp strcasecmp strncasecmp memcmp puts fputs fputc putc printf fprintf atoi atol atoll atof __assert_fail __ctype_b_loc "
            "__errno_location __CPROVER_assume __VERIFIER_assume __CPROVER_assert __VERIFIER_assert __CPROVER_havoc_object __CPROVER_r_ok __CPROVER_w_ok "
            "__CPROVER_rw_ok __CPROVER_same_object __CPROVER_POINTER_OBJECT __CPROVER_POINTER_OFFSET __CPROVER_OBJECT_SIZE __CPROVER_DYNAMIC_OBJECT "
            "__CPROVER_LIVE_OBJECT __builtin_expect __builtin_prefetch __builtin_constant_p __builtin_object_size __builtin_dynamic_object_size "
            "__builtin_nan __builtin_nanf"
        ).split(),
        Library(),
    ),
}
LEFT_OPEN_BY_THE_HARNESS = "nondet_"


def _function(name: str, *, gets_a_pointer: bool) -> Library | None:
    reads_no_memory = name.startswith(LEFT_OPEN_BY_THE_HARNESS) or not gets_a_pointer
    return LIBRARY.get(name) or (Library() if reads_no_memory else None)


def library_function(call: dict) -> Library | None:
    library = _function(called_function(call), gets_a_pointer=any(map(is_a_pointer, [call, *inner(call)[1:]])))
    return None if library is None or len(inner(call)) <= library.parameters else library


def _is_a_known_call(call: dict, project: Collection[str]) -> bool:
    called = called_function(call)
    return called is None or called in project or library_function(call) is not None


def _may_write_as_a_value(reference: dict, project: Collection[str]) -> bool:
    declared = reference["referencedDecl"]
    if declared["kind"] != FUNCTION_DECL or declared["name"] in project:
        return False
    library = _function(declared["name"], gets_a_pointer=POINTER in reference["type"]["qualType"])
    return library is None or bool(library.writes) or library.result in (Result.ITS_ARGUMENT, Result.INSIDE_ITS_ARGUMENT)


def _is_known(node: dict, project: Collection[str]) -> bool:
    kind = node["kind"]
    if kind == ENUM_DECL:
        return all(part["kind"] != PACKED for part in inner(node))
    if kind.endswith(ATTRIBUTE_SUFFIX):
        return kind in ATTRIBUTES
    if "castKind" in node:
        return node["castKind"] in CONVERSIONS
    if kind in OPERATORS:
        return node["opcode"] in OPERATORS[kind]
    return kind in NODES and (kind != CALL or _is_a_known_call(node, project)) and (kind != ATOMIC_ACCESS or node["name"] in ATOMIC_ACCESSES)


def _has_an_unknown_form(unit: Unit, functions: Collection[str]) -> bool:
    nodes = list(unit.nodes())
    called = {id(without_casts(inner(node)[0])) for node in nodes if node["kind"] == CALL}
    values = (node for node in nodes if node["kind"] == REFERENCE and id(node) not in called)
    return not all(_is_known(node, functions) for node in nodes) or any(_may_write_as_a_value(value, functions) for value in values)


def has_an_unknown_form(units: Sequence[Unit]) -> bool:
    shared = {name for unit in units for name in unit.functions.keys() - unit.static_functions}
    return any(_has_an_unknown_form(unit, shared | unit.functions.keys()) for unit in units)
