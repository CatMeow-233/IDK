from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from enum import Enum
from typing import NamedTuple

from leanc.lang.clang_ast import ASM_LABEL_KIND, FUNCTION_BODY_KIND, FUNCTION_DECL, PLACE_KEY, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, REFERENCE, UNARY_OPERATOR, Unit, called_function, inner, is_in_the_project, nodes,
)
from leanc.rules.clang_tree import ATTRIBUTE_SUFFIX, ENUM_DECL, KEPT_CHILDREN, without_casts
from leanc.rules.pointer_sources import is_a_pointer
from leanc.rules.reached_code import reached_declarations

__all__ = [
    "ATOMIC_ACCESS", "ATOMIC_ACCESSES", "ATTRIBUTES", "CONVERSIONS", "LIBRARY", "LOCKED_ACCESSES", "NODES", "OPERATORS", "OVERFLOW_CHECKS", "Doubt", "HeldBy", "Library", "Result", "Writes", "library_function",
    "unknown_forms",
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
    BYTES = "one byte, as often as the length says, with a check of the array and of the pointer that they may end in"
    COPIED_BYTES = "as many copied bytes as the length says, with the same checks"


class Result(Enum):
    AN_OBJECT_OF_THE_LIBRARY = "a number, or a pointer to one object of the library"
    ITS_ARGUMENT = "the first argument"
    INSIDE_ITS_ARGUMENT = "a character behind the first argument"
    A_NEW_BLOCK = "a block that no other pointer names"
    A_MOVED_BLOCK = "the first argument, or a new block with its bytes"
    UNKNOWN = "a pointer that the program stored, or that the harness leaves open"


class Library(NamedTuple):
    writes: Mapping[int, Writes] = {}
    result: Result = Result.AN_OBJECT_OF_THE_LIBRARY
    copied_from: int | None = None
    length: int | None = None
    keeps_a_place_of: int | None = None

    @property
    def parameters(self) -> int:
        return 1 + max((at for at in (*self.writes, self.copied_from, self.length, self.keeps_a_place_of) if at is not None), default=-1)


class Doubt(NamedTuple):
    why: str
    place: tuple[str, int] | None = None

    @classmethod
    def about(cls, why: str, node: dict) -> Doubt:
        return cls(why, tuple(node[PLACE_KEY]) if PLACE_KEY in node else None)

    def shown(self) -> str:
        return f"{'' if self.place is None else '{}:{}: '.format(*self.place)}{self.why}"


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
    "TransparentUnionAttr UnavailableAttr UnusedAttr UsedAttr VisibilityAttr WarnUnusedResultAttr WeakAttr".split()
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
_BYTES, _COPIED, _TEXT = {0: Writes.BYTES}, {0: Writes.COPIED_BYTES}, {0: Writes.A_TEXT}
LIBRARY: dict[str, Library] = {
    **dict.fromkeys(("memcpy", "memmove"), Library(_COPIED, Result.ITS_ARGUMENT, copied_from=1, length=2)),
    **dict.fromkeys(("memset", "__builtin_memset"), Library(_BYTES, Result.ITS_ARGUMENT, length=2)),
    "bzero": Library(_BYTES, length=1),
    **dict.fromkeys(("strcpy", "strcat", "strncpy", "strncat"), Library(_TEXT, Result.ITS_ARGUMENT)),
    **dict.fromkeys(("sprintf", "snprintf"), Library(_TEXT)),
    **dict.fromkeys(("strchr", "strrchr", "strstr", "memchr"), Library(result=Result.INSIDE_ITS_ARGUMENT)),
    **dict.fromkeys(
        (f"{prefix}{name}" for prefix in ("", "__isoc23_") for name in ("strtol", "strtoll", "strtoul", "strtoull", "strtoimax", "strtoumax")),
        Library({1: Writes.ONE_ELEMENT}, keeps_a_place_of=0),
    ),
    **dict.fromkeys(("strtod", "strtof", "strtold"), Library({1: Writes.ONE_ELEMENT}, keeps_a_place_of=0)),
    **dict.fromkeys(("malloc", "calloc"), Library(result=Result.A_NEW_BLOCK)),
    "realloc": Library(result=Result.A_MOVED_BLOCK),
    **dict.fromkeys(("time", "__atomic_clear", "__atomic_test_and_set"), Library({0: Writes.ONE_ELEMENT})),
    **dict.fromkeys(LOCKED_ACCESSES, Library({0: Writes.ONE_ELEMENT}, Result.UNKNOWN)),
    **dict.fromkeys(("__builtin_va_start", "__builtin_va_end", "__builtin_va_copy"), Library({0: Writes.ONE_UNCHECKED_ELEMENT})),
    **dict.fromkeys(OVERFLOW_CHECKS, Library({2: Writes.ONE_UNCHECKED_ELEMENT})),
    **dict.fromkeys(
        (
            "free strlen strnlen strcmp strncmp strcasecmp strncasecmp memcmp puts fputs fputc putc printf fprintf atoi atol atoll atof __assert_fail __ctype_b_loc "
            "__ctype_tolower_loc __ctype_toupper_loc __errno_location __CPROVER_assume __VERIFIER_assume __CPROVER_assert __VERIFIER_assert __CPROVER_havoc_object __CPROVER_r_ok __CPROVER_w_ok "
            "__CPROVER_rw_ok __CPROVER_same_object __CPROVER_POINTER_OBJECT __CPROVER_POINTER_OFFSET __CPROVER_OBJECT_SIZE __CPROVER_DYNAMIC_OBJECT "
            "__CPROVER_LIVE_OBJECT __builtin_expect __builtin_prefetch __builtin_constant_p __builtin_object_size __builtin_dynamic_object_size "
            "__builtin_nan __builtin_nanf"
        ).split(),
        Library(),
    ),
}
LEFT_OPEN_BY_THE_HARNESS = Library(result=Result.UNKNOWN)
UNKNOWN_FUNCTION = "Lean C has no entry for {name}()"
UNKNOWN_CODE = "Lean C does not know what this code writes (clang calls it {form})"


def _function(name: str, *, gets_a_pointer: bool) -> Library | None:
    if name.startswith("nondet_"):
        return LEFT_OPEN_BY_THE_HARNESS
    return LIBRARY.get(name) or (None if gets_a_pointer else Library())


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
    return library is None or bool(library.writes)


def _unknown_form(node: dict) -> str | None:
    kind = node["kind"]
    if kind == ENUM_DECL:
        return PACKED if any(part["kind"] == PACKED for part in inner(node)) else None
    if kind.endswith(ATTRIBUTE_SUFFIX):
        return None if kind in ATTRIBUTES else kind
    if "castKind" in node:
        return None if node["castKind"] in CONVERSIONS else node["castKind"]
    if kind in OPERATORS:
        return None if node["opcode"] in OPERATORS[kind] else f"{kind} {node['opcode']}"
    if kind == ATOMIC_ACCESS:
        return None if node["name"] in ATOMIC_ACCESSES else node["name"]
    return None if kind in NODES else kind


def _has_a_second_name(node: dict) -> bool:
    has_linkage = node["kind"] in (FUNCTION_DECL, VAR_DECL) and node.get(STORAGE_CLASS_KEY) != "register"
    return has_linkage and any(part["kind"] == ASM_LABEL_KIND and is_in_the_project(part) for part in inner(node))


def _doubts(declaration: dict, functions: Collection[str], *, with_attributes: bool) -> Iterator[Doubt]:
    code = list(nodes(declaration))
    called = {id(without_casts(inner(node)[0])) for node in code if node["kind"] == CALL}
    for node in code:
        form = ASM_LABEL_KIND if _has_a_second_name(node) else _unknown_form(node)
        if form is not None:
            if with_attributes or not form.endswith(ATTRIBUTE_SUFFIX):
                yield Doubt.about(UNKNOWN_CODE.format(form=form), node)
        elif node["kind"] == CALL and not _is_a_known_call(node, functions):
            yield Doubt.about(UNKNOWN_FUNCTION.format(name=called_function(node)), node)
        elif node["kind"] == REFERENCE and id(node) not in called and _may_write_as_a_value(node, functions):
            yield Doubt.about(UNKNOWN_FUNCTION.format(name=node["referencedDecl"]["name"]), node)


def unknown_forms(units: Sequence[Unit], *, with_attributes: bool = True) -> Iterator[Doubt]:
    shared, reached = {name for unit in units for name in unit.functions.keys() - unit.static_functions}, reached_declarations(units)
    for unit in units:
        functions = shared | unit.functions.keys()
        for declaration in unit.declarations:
            if declaration["kind"] != FUNCTION_DECL or id(declaration) in reached:
                yield from _doubts(declaration, functions, with_attributes=with_attributes)
            elif with_attributes:
                without_code = [part for part in inner(declaration) if part["kind"] != FUNCTION_BODY_KIND]
                yield from _doubts({**declaration, KEPT_CHILDREN: without_code}, functions, with_attributes=True)
