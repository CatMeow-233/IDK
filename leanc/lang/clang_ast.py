from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

__all__ = [
    "ASM_LABEL_KIND",
    "FUNCTION_BODY_KIND",
    "FUNCTION_DECL",
    "INLINE_KEY",
    "INNER_KEY",
    "KIND_KEY",
    "LISTS_OF_NODES",
    "NAME_KEY",
    "PLACE_KEY",
    "RECORD_DECL",
    "EXTERN_STORAGE",
    "STATIC_STORAGE",
    "STORAGE_CLASS_KEY",
    "TYPEDEF_DECL",
    "VAR_DECL",
    "ClangAstError",
    "CodeOrigin",
    "FileRole",
    "SYSTEM_ROLES",
    "Reference",
    "UnitAstFacts",
    "check_lists_of_nodes",
    "implicit_builtin_names",
    "is_constant_object",
    "placed_declarations",
    "top_level_declared_names",
    "unit_ast_facts",
]

ROOT_KIND = "TranslationUnitDecl"
KIND_KEY = "kind"
INNER_KEY = "inner"
LISTS_OF_NODES = ("array_filler", INNER_KEY)
NAME_KEY = "name"
LOC_KEY = "loc"
RANGE_KEY = "range"
BEGIN_KEY = "begin"
OFFSET_KEY = "offset"
FILE_KEY = "file"
TOKEN_LENGTH_KEY = "tokLen"
COLUMN_KEY = "col"
SPELLING_KEY = "spellingLoc"
EXPANSION_KEY = "expansionLoc"
STORAGE_CLASS_KEY = "storageClass"
IMPLICIT_KEY = "isImplicit"
REFERENCED_DECL_KEY = "referencedDecl"
PLACE_KEY = "expandedAt"
FUNCTION_DECL = "FunctionDecl"
RECORD_DECL = "RecordDecl"
TYPEDEF_DECL = "TypedefDecl"
VAR_DECL = "VarDecl"
DECLARATION_KINDS = frozenset({FUNCTION_DECL, VAR_DECL})
REFERENCE_KIND = "DeclRefExpr"
COMPOUND_LITERAL_KIND = "CompoundLiteralExpr"
ASM_LABEL_KIND = "AsmLabelAttr"
FUNCTION_BODY_KIND = "CompoundStmt"
STATIC_STORAGE = "static"
EXTERN_STORAGE = "extern"
ID_KEY = "id"
INLINE_KEY = "inline"
TYPE_KEY = "type"
QUALIFIED_TYPE_KEYS = ("desugaredQualType", "qualType")
CALL_OPEN = b"("
HORIZONTAL_SPACE = b" \t"
NAME_ENCODING = "utf-8"
CONSTANT_OBJECT_TYPE_RE = re.compile(
    r"const ([^*()]|\(unnamed [^()]*\))*$|.*\*const(\[[0-9]*\])*$|[^()]*(\(\*)*\(\*const(\[[0-9]*\])*\)"
)


class ClangAstError(ValueError):
    pass


class FileRole(Enum):
    PROTECTED = "protected header"
    PROJECT = "project file"
    SYSTEM = "system file"
    ALIASED = "aliased path"
    PSEUDO = "pseudo file"


SYSTEM_ROLES = frozenset({FileRole.SYSTEM, FileRole.ALIASED})
HEADER_ROLES = SYSTEM_ROLES | {FileRole.PROTECTED}


class CodeOrigin(Enum):
    PROTECTED_HEADER = "protected header code"
    SYSTEM = "system header code"
    OTHER = "other code"


@dataclass(frozen=True)
class Reference:
    origin: CodeOrigin
    declaration_kind: str
    spelled_call: bool


@dataclass(frozen=True)
class UnitAstFacts:
    protected_declared: frozenset[str]
    system_declared: Mapping[str, str]
    implicit_declared: frozenset[str]
    references: Mapping[str, tuple[Reference, ...]]
    editable_declared: frozenset[str] = frozenset()
    protected_declared_in: Mapping[str, str] = field(default_factory=dict)
    inline_file_local_use: Mapping[str, str] = field(default_factory=dict)
    editable_defined: frozenset[str] = frozenset()
    protected_defined_in: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Position:
    file: str
    offset: int
    token_length: int


@dataclass(frozen=True)
class _Located:
    spelling: _Position | None
    expansion: _Position | None
    in_macro: bool


@dataclass
class _Scope:
    origin: CodeOrigin = CodeOrigin.OTHER
    protected_definition: str | None = None
    protected_object: str | None = None


@dataclass
class _Collected:
    protected_declared: set[str] = field(default_factory=set)
    system_declared: dict[str, str] = field(default_factory=dict)
    implicit_declared: set[str] = field(default_factory=set)
    references: dict[str, list[Reference]] = field(default_factory=dict)
    editable_declared: set[str] = field(default_factory=set)
    editable_defined: set[str] = field(default_factory=set)
    protected_defined_in: dict[str, str] = field(default_factory=dict)
    protected_declared_in: dict[str, str] = field(default_factory=dict)
    protected_inline: set[str] = field(default_factory=set)
    protected_uses: dict[str, set[str]] = field(default_factory=dict)
    file_local: set[str] = field(default_factory=set)
    editable_file_scope: set[str] = field(default_factory=set)
    writable: set[str] = field(default_factory=set)

    def inline_file_local_use(self) -> dict[str, str]:
        own_copies = self.file_local & (self.editable_file_scope | self.writable)
        found: dict[str, str] = {}
        for name in self.protected_inline:
            pending, seen = [name], {name}
            while pending:
                used = self.protected_uses.get(pending.pop(), set()) & self.file_local
                if used & own_copies:
                    found[name] = min(used & own_copies)
                    break
                pending.extend(used - seen)
                seen |= used
        return found


def _object(value: Any, what: str) -> dict:
    if not isinstance(value, dict):
        raise ClangAstError(f"{what} is not a JSON object")
    return value


def _integer(location: dict, key: str) -> int:
    value = location.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ClangAstError(f"location field {key!r} is not a non-negative integer: {location!r}")
    return value


def _text(node: dict, key: str) -> str | None:
    value = node.get(key)
    if value is not None and not isinstance(value, str):
        raise ClangAstError(f"field {key!r} is not a string in a {node.get(KIND_KEY)!r} node")
    return value


def _is_bare_location(value: dict) -> bool:
    return OFFSET_KEY in value and KIND_KEY not in value


def _is_macro_location(value: dict) -> bool:
    return SPELLING_KEY in value or EXPANSION_KEY in value


class _Cursor:
    def __init__(self) -> None:
        self.file: str | None = None

    def bare(self, value: Any) -> _Position | None:
        location = _object(value, "a location")
        if not location:
            return None
        if OFFSET_KEY not in location or COLUMN_KEY not in location or TOKEN_LENGTH_KEY not in location:
            raise ClangAstError(f"location without offset, col or tokLen: {location!r}")
        named = _text(location, FILE_KEY)
        if named is not None:
            self.file = named
        if self.file is None:
            raise ClangAstError(f"location before any file name: {location!r}")
        return _Position(self.file, _integer(location, OFFSET_KEY), _integer(location, TOKEN_LENGTH_KEY))

    def located(self, value: Any) -> _Located:
        location = _object(value, "a location")
        if not _is_macro_location(location):
            bare = self.bare(location)
            return _Located(bare, bare, False)
        decoded: dict[str, _Position | None] = {SPELLING_KEY: None, EXPANSION_KEY: None}
        for key, part in location.items():
            if key in decoded:
                decoded[key] = self.bare(part)
        return _Located(decoded[SPELLING_KEY], decoded[EXPANSION_KEY], True)


class _FactsWalker:
    def __init__(self, role_of: Callable[[str], FileRole], protected_bytes: Callable[[str], bytes]) -> None:
        self.role_of = role_of
        self.protected_bytes = protected_bytes
        self.cursor = _Cursor()
        self.collected = _Collected()
        self.roles: dict[str, FileRole] = {}
        self.block_objects: set[Any] = set()

    def role(self, position: _Position | None) -> FileRole | None:
        if position is None:
            return None
        if position.file not in self.roles:
            self.roles[position.file] = self.role_of(position.file)
        return self.roles[position.file]

    def check_token(self, position: _Position, name: str) -> None:
        spelled = self.protected_bytes(position.file)[position.offset : position.offset + position.token_length]
        if spelled != name.encode(NAME_ENCODING):
            raise ClangAstError(f"{position.file}@{position.offset}: the AST names {name!r} but the file spells {spelled!r}")

    def spelled_call(self, position: _Position) -> bool:
        following = self.protected_bytes(position.file)[position.offset + position.token_length :]
        return following.lstrip(HORIZONTAL_SPACE).startswith(CALL_OPEN)

    def both_in(self, located: _Located, roles: frozenset[FileRole]) -> bool:
        return self.role(located.spelling) in roles and self.role(located.expansion) in roles

    def scope_origin(self, located: _Located) -> CodeOrigin:
        if self.both_in(located, frozenset({FileRole.PROTECTED})):
            return CodeOrigin.PROTECTED_HEADER
        if self.both_in(located, SYSTEM_ROLES):
            return CodeOrigin.SYSTEM
        return CodeOrigin.OTHER

    def walk(self, root: dict) -> None:
        stack: list[_Deferred | _Pending] = [_Pending(child, None, True) for child in reversed(_top_level(root))]
        while stack:
            item = stack.pop()
            if isinstance(item, _Deferred):
                item.action(item.node, item.value, item.scope, item.top_level)
            elif isinstance(item.value, list):
                stack.extend(_Pending(child, item.scope, False) for child in reversed(item.value))
            elif isinstance(item.value, dict):
                stack.extend(reversed(self.visit(item.value, item.scope, item.top_level)))

    def visit(self, value: dict, scope: _Scope | None, top_level: bool) -> list[_Deferred | _Pending]:
        if KIND_KEY not in value:
            if _is_bare_location(value):
                self.cursor.bare(value)
                return []
            if _is_macro_location(value):
                self.cursor.located(value)
                return []
            return [_Pending(child, scope, False) for child in value.values()]
        own_scope = _Scope() if top_level else scope
        pending: list[_Deferred | _Pending] = []
        for key, child in value.items():
            if key == LOC_KEY:
                pending.append(_Deferred(self.declaration, value, child, own_scope, top_level))
            elif key == RANGE_KEY:
                pending.append(_Deferred(self.range, value, child, own_scope, top_level))
            elif isinstance(child, (dict, list)):
                pending.append(_Pending(child, own_scope, False))
        return pending

    def declaration(self, node: dict, location: Any, scope: _Scope | None, top_level: bool) -> None:
        located = self.cursor.located(location)
        if node.get(KIND_KEY) in DECLARATION_KINDS:
            self.note_editable_declaration(node, located)
            self.note_function_definition(node, located)
        if not top_level or scope is None:
            if node.get(KIND_KEY) == VAR_DECL and node.get(STORAGE_CLASS_KEY) != EXTERN_STORAGE:
                self.note_block_object(node, scope)
            return
        scope.origin = self.scope_origin(located)
        if node.get(KIND_KEY) in DECLARATION_KINDS:
            self.note_file_scope(node, scope, located)
            self.top_level_declaration(node, located)

    def note_block_object(self, node: dict, scope: _Scope | None) -> None:
        self.block_objects.add(node.get(ID_KEY))
        keeps_state = node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE and not is_constant_object(node)
        if keeps_state and scope is not None and scope.protected_definition is not None:
            self.collected.writable.add(scope.protected_definition)

    def note_compound_literal(self, node: dict, scope: _Scope) -> None:
        if scope.protected_object is not None and not is_constant_object(node):
            self.collected.writable.add(scope.protected_object)

    def note_file_scope(self, node: dict, scope: _Scope, located: _Located) -> None:
        name = _text(node, NAME_KEY)
        if not name:
            return
        if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE:
            self.collected.file_local.add(name)
        if scope.origin is CodeOrigin.OTHER:
            self.collected.editable_file_scope.add(name)
        is_object = node.get(KIND_KEY) == VAR_DECL
        if is_object and not is_constant_object(node):
            self.collected.writable.add(name)
        if self.roles_that_name(located) == {FileRole.PROTECTED}:
            scope.protected_definition = name
            scope.protected_object = name if is_object else None
            if node.get(INLINE_KEY) is True:
                self.collected.protected_inline.add(name)

    def note_editable_declaration(self, node: dict, located: _Located) -> None:
        name = _text(node, NAME_KEY)
        if not name or node.get(IMPLICIT_KEY) is True:
            return
        if self.both_in(located, frozenset({FileRole.PROTECTED})) or self.both_in(located, SYSTEM_ROLES):
            return
        self.collected.editable_declared.add(name)

    def roles_that_name(self, located: _Located) -> frozenset[FileRole | None]:
        spelled, expanded = self.role(located.spelling), self.role(located.expansion)
        return frozenset({expanded} if spelled is FileRole.PSEUDO else {spelled, expanded})

    def note_function_definition(self, node: dict, located: _Located) -> None:
        name = _text(node, NAME_KEY)
        if not name or node.get(KIND_KEY) != FUNCTION_DECL or not _has_inner(node, FUNCTION_BODY_KIND):
            return
        roles = self.roles_that_name(located)
        if not roles <= HEADER_ROLES or located.expansion is None:
            self.collected.editable_defined.add(name)
        elif FileRole.PROTECTED in roles:
            self.collected.protected_defined_in.setdefault(name, located.expansion.file)

    def top_level_declaration(self, node: dict, located: _Located) -> None:
        name = _text(node, NAME_KEY)
        if not name:
            return
        if node.get(IMPLICIT_KEY) is True:
            self.collected.implicit_declared.add(name)
            return
        if located.spelling is None or located.expansion is None:
            raise ClangAstError(f"declaration of {name!r} has no location")
        spelled, expanded = self.role(located.spelling), self.role(located.expansion)
        if spelled in SYSTEM_ROLES or expanded in SYSTEM_ROLES:
            where = located.spelling.file if spelled in SYSTEM_ROLES else located.expansion.file
            self.collected.system_declared.setdefault(name, where)
        if spelled is not FileRole.PROTECTED or expanded is not FileRole.PROTECTED:
            return
        self.check_token(located.spelling, name)
        if node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE and not _has_inner(node, ASM_LABEL_KIND):
            self.collected.protected_declared.add(name)
            self.collected.protected_declared_in.setdefault(name, located.spelling.file)

    def range(self, node: dict, value: Any, scope: _Scope | None, top_level: bool) -> None:
        bounds = _object(value, "a source range")
        begin: _Located | None = None
        for key, part in bounds.items():
            decoded = self.cursor.located(part)
            if key == BEGIN_KEY:
                begin = decoded
        if node.get(KIND_KEY) == REFERENCE_KIND and begin is not None:
            self.reference(node, begin, scope)
        elif node.get(KIND_KEY) == COMPOUND_LITERAL_KIND and scope is not None:
            self.note_compound_literal(node, scope)

    def reference(self, node: dict, begin: _Located, scope: _Scope | None) -> None:
        target = _object(node.get(REFERENCED_DECL_KEY), "referencedDecl")
        kind = target.get(KIND_KEY)
        if kind not in DECLARATION_KINDS:
            return
        name = _text(target, NAME_KEY)
        if not name:
            raise ClangAstError("a reference to a function or variable has no name")
        self.collected.references.setdefault(name, []).append(self.classify_reference(name, kind, begin, scope))
        if scope is not None and scope.protected_definition is not None and target.get(ID_KEY, name) not in self.block_objects:
            self.collected.protected_uses.setdefault(scope.protected_definition, set()).add(name)

    def classify_reference(self, name: str, kind: str, begin: _Located, scope: _Scope | None) -> Reference:
        enclosing = scope.origin if scope is not None else CodeOrigin.OTHER
        spelled = self.role(begin.spelling)
        if spelled is FileRole.PROTECTED and begin.spelling is not None:
            self.check_token(begin.spelling, name)
        if enclosing is CodeOrigin.SYSTEM or self.both_in(begin, SYSTEM_ROLES):
            return Reference(CodeOrigin.SYSTEM, kind, False)
        if spelled is FileRole.PROTECTED and begin.spelling is not None and (
            begin.in_macro or enclosing is CodeOrigin.PROTECTED_HEADER
        ):
            return Reference(CodeOrigin.PROTECTED_HEADER, kind, self.spelled_call(begin.spelling))
        return Reference(CodeOrigin.OTHER, kind, False)


@dataclass(frozen=True)
class _Pending:
    value: Any
    scope: _Scope | None
    top_level: bool


@dataclass(frozen=True)
class _Deferred:
    action: Callable[[dict, Any, _Scope | None, bool], None]
    node: dict
    value: Any
    scope: _Scope | None
    top_level: bool


def _has_inner(node: dict, kind: str) -> bool:
    inner = node.get(INNER_KEY, [])
    return isinstance(inner, list) and any(isinstance(item, dict) and item.get(KIND_KEY) == kind for item in inner)


def is_constant_object(node: dict) -> bool:
    qualified = _object(node.get(TYPE_KEY, {}), "a type")
    spelled = next((qualified[key] for key in QUALIFIED_TYPE_KEYS if key in qualified), "")
    return bool(CONSTANT_OBJECT_TYPE_RE.match(spelled))


def _top_level(root: Any) -> list:
    tree = _object(root, "the AST root")
    inner = tree.get(INNER_KEY, [])
    if tree.get(KIND_KEY) != ROOT_KIND or not isinstance(inner, list):
        raise ClangAstError(f"the AST root is not a {ROOT_KIND} with an inner list")
    return inner


def _parsed(dump: str) -> dict:
    try:
        tree = json.loads(dump)
    except json.JSONDecodeError as error:
        raise ClangAstError(f"not valid JSON ({error.msg} at offset {error.pos})") from error
    except RecursionError as error:
        raise ClangAstError("nested too deeply for Lean C's JSON reader") from error
    return _object(tree, "the AST root")


def unit_ast_facts(
    dump: str, role_of: Callable[[str], FileRole], protected_bytes: Callable[[str], bytes]
) -> UnitAstFacts:
    walker = _FactsWalker(role_of, protected_bytes)
    walker.walk(_parsed(dump))
    collected = walker.collected
    return UnitAstFacts(
        protected_declared=frozenset(collected.protected_declared),
        system_declared=dict(collected.system_declared),
        implicit_declared=frozenset(collected.implicit_declared),
        references={name: tuple(found) for name, found in collected.references.items()},
        editable_declared=frozenset(collected.editable_declared),
        protected_declared_in=dict(collected.protected_declared_in),
        inline_file_local_use=collected.inline_file_local_use(),
        editable_defined=frozenset(collected.editable_defined),
        protected_defined_in=dict(collected.protected_defined_in),
    )


def implicit_builtin_names(dump: str) -> frozenset[str]:
    names: set[str] = set()
    for node in _top_level(_parsed(dump)):
        declaration = _object(node, "a top-level node")
        name = _text(declaration, NAME_KEY)
        if declaration.get(KIND_KEY) == FUNCTION_DECL and declaration.get(IMPLICIT_KEY) is True and name:
            names.add(name)
    return frozenset(names)


def top_level_declared_names(dump: str) -> frozenset[str]:
    names: set[str] = set()
    for node in _top_level(_parsed(dump)):
        declaration = _object(node, "a top-level node")
        name = _text(declaration, NAME_KEY)
        if declaration.get(KIND_KEY) in DECLARATION_KINDS and name:
            names.add(name)
    return frozenset(names)


def _place(node: dict, cursor: _Cursor) -> None:
    if LOC_KEY in node:
        cursor.located(node[LOC_KEY])
    for bound, value in _object(node.get(RANGE_KEY, {}), "a source range").items():
        expansion = cursor.located(value).expansion
        if bound == BEGIN_KEY and expansion is not None:
            node[PLACE_KEY] = (expansion.file, expansion.offset)


def _is_node(value: Any) -> bool:
    return isinstance(value, dict) and KIND_KEY in value


def check_lists_of_nodes(node: dict) -> None:
    for key, value in node.items():
        if isinstance(value, list) and key not in LISTS_OF_NODES and any(map(_is_node, value)):
            raise ClangAstError(f"a {node[KIND_KEY]} node holds nodes under the unknown key {key!r}")


def placed_declarations(dump: str) -> list[dict]:
    declarations = _top_level(_parsed(dump))
    cursor = _Cursor()
    stack: list[Any] = [declarations]
    while stack:
        value = stack.pop()
        if isinstance(value, list):
            stack.extend(reversed(value))
        elif isinstance(value, dict):
            if KIND_KEY in value:
                _place(value, cursor)
                check_lists_of_nodes(value)
            elif _is_bare_location(value) or _is_macro_location(value):
                cursor.located(value)
                continue
            stack.extend(reversed([child for key, child in value.items() if key not in (LOC_KEY, RANGE_KEY)]))
    return [declaration for declaration in declarations if PLACE_KEY in declaration]
