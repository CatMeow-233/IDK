from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from leanc.foundation.models import PolicyViolation
from leanc.lang.c_identifiers import RESERVED_IDENTIFIER_RE
from leanc.lang.c_lexer import CSource
from leanc.lang.clang_ast import FUNCTION_DECL, CodeOrigin, Reference, UnitAstFacts
from leanc.rules.c_names import (
    ALLOWED_IMPORTS,
    COMPILER_RT_ARITHMETIC_HELPER_RE,
    CTYPE_TABLE_FUNCTIONS,
    LIBC_NAMES,
    LIBRARY_FUNCTIONS_WITH_CBMC_MODEL,
    LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL,
    TERMINATION_NAMES,
    forbidden_definition,
    is_dangerous_import,
    is_verifier_hook,
)
from leanc.rules.cbmc_library_models import (
    CBMC_LIBRARY_MODELS,
    CBMC_LIBRARY_MODELS_VERSION,
    CBMC_MODEL_INTERNAL_HELPERS,
)
from leanc.rules.findings import Problem, first_mention_line, violation
from leanc.rules.glibc_names import GLIBC_NAMES, GLIBC_NAMES_LIBRARIES, GLIBC_NAMES_VERSION
from leanc.rules.iso_c_library import ISO_C_LIBRARY_NAMES, ISO_C_LIBRARY_REVISION
from leanc.rules.symbol_types import (
    INDIRECT_FUNCTION_TYPES,
    UNDEFINED_TYPES,
    WEAK_DEFINITION_TYPES,
    WEAK_UNDEFINED_TYPES,
    has_external_linkage,
)
from leanc.specs.model import Spec

__all__ = [
    "LibraryReason",
    "ProtectedInterface",
    "SymbolInterface",
    "check_object_symbols",
    "header_called",
    "library_reasons",
    "protected_interface",
    "unit_interface",
]


SYSTEM_FILE = "a system header, or a file entered through /proc or /dev, that"


class LibraryReason(Enum):
    C_LIBRARY = "a C library name"
    ISO_C = f"an ISO {ISO_C_LIBRARY_REVISION} library name"
    CBMC_MODEL = f"CBMC {CBMC_LIBRARY_MODELS_VERSION} has a library model for it"
    CBMC_MODEL_HELPER = f"CBMC {CBMC_LIBRARY_MODELS_VERSION}'s library models define and call it internally"
    HARNESS_SYSTEM_HEADER = f"{SYSTEM_FILE} the verification harness includes declares it"
    INDUCTIVE_HARNESS_SYSTEM_HEADER = f"{SYSTEM_FILE} the inductive harness includes declares it"
    DRIVER_SYSTEM_HEADER = f"{SYSTEM_FILE} the test driver includes declares it"
    UNIT_SYSTEM_HEADER = f"{SYSTEM_FILE} {{unit}} includes declares it ({{file}})"
    UNIT_CBMC_SYSTEM_HEADER = f"{SYSTEM_FILE} an editable file includes declares it in CBMC's gnu-mode preprocessing"
    CLANG_BUILTIN = "clang knows it as a C library built-in"
    CLANG_GNU_BUILTIN = "clang knows it as a C library built-in in gnu mode, whatever compile.flags say"
    GLIBC = (
        f"glibc {GLIBC_NAMES_VERSION}'s headers declare it (with _GNU_SOURCE, to gcc, or in a pre-C11 X/Open mode) or its "
        f"shared libraries ({', '.join(GLIBC_NAMES_LIBRARIES)}) export it, per Lean C's pinned glibc name list"
    )
    RESERVED = "a reserved identifier: it belongs to the C implementation, never to the project"


PROTECTED_CHANGE = "the fix changes protected files, which then need a new approval (leanc spec approve)"
ALLOWED_LIBRARY_NAMES = (
    f"allowed: {', '.join(sorted(LIBRARY_FUNCTIONS_WITH_CBMC_MODEL))}, and what assert(), errno, stdout and stderr "
    f"expand to; also admitted, but CBMC {CBMC_LIBRARY_MODELS_VERSION} has no body for them, so a call keeps the cbmc "
    f"gate from passing: {', '.join(sorted(LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL))}"
)
COMPILER_BUILTIN_PREFIX = "__builtin_"
COMPILER_BUILTIN_BODY = (
    "defines function {name}(), a compiler built-in: clang calls this body, but CBMC may compute the call itself and ignore "
    f"it. An edit of the editable files cannot fix it; {PROTECTED_CHANGE}: rename the function in the protected header"
)
CTYPE_PROBLEM = (
    "imports '{name}', the C library's character table behind the <ctype.h> macros: CBMC has no model of it, and a "
    "wrapper in a protected header that uses the macro imports the same table. {use}. An edit of the editable files can "
    "fix it: write an explicit range test instead, for example c >= '0' && c <= '9'"
)


@dataclass(frozen=True)
class ProtectedInterface:
    project_api: frozenset[str]
    library: Mapping[str, str]
    header_declared: frozenset[str] = frozenset()
    declared_in: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SymbolInterface:
    project_api: frozenset[str]
    library: Mapping[str, str]
    header_called: frozenset[str]
    header_declared: frozenset[str] = frozenset()
    declared_in: Mapping[str, str] = field(default_factory=dict)
    native_definitions: Mapping[str, frozenset[str]] = field(default_factory=dict)
    native_replaceable: Mapping[str, frozenset[str]] = field(default_factory=dict)
    inline_file_local_use: Mapping[str, str] = field(default_factory=dict)
    editable_defined: frozenset[str] = frozenset()
    protected_defined_in: Mapping[str, str] = field(default_factory=dict)


def library_reasons(
    units: Mapping[str, UnitAstFacts],
    harness_system: frozenset[str],
    driver_system: frozenset[str],
    unit_gnu_system: frozenset[str],
    gnu_builtins: frozenset[str],
    inductive_harness_system: frozenset[str] = frozenset(),
) -> dict[str, str]:
    library: dict[str, str] = {}
    for name in LIBC_NAMES:
        library.setdefault(name, LibraryReason.C_LIBRARY.value)
    for name in ISO_C_LIBRARY_NAMES:
        library.setdefault(name, LibraryReason.ISO_C.value)
    for name in CBMC_LIBRARY_MODELS:
        library.setdefault(name, LibraryReason.CBMC_MODEL.value)
    for name in CBMC_MODEL_INTERNAL_HELPERS:
        library.setdefault(name, LibraryReason.CBMC_MODEL_HELPER.value)
    for name in harness_system:
        library.setdefault(name, LibraryReason.HARNESS_SYSTEM_HEADER.value)
    for name in inductive_harness_system:
        library.setdefault(name, LibraryReason.INDUCTIVE_HARNESS_SYSTEM_HEADER.value)
    for name in driver_system:
        library.setdefault(name, LibraryReason.DRIVER_SYSTEM_HEADER.value)
    for unit, facts in units.items():
        for name, file in facts.system_declared.items():
            library.setdefault(name, LibraryReason.UNIT_SYSTEM_HEADER.value.format(unit=unit, file=file))
    for name in unit_gnu_system:
        library.setdefault(name, LibraryReason.UNIT_CBMC_SYSTEM_HEADER.value)
    for facts in units.values():
        for name in facts.implicit_declared:
            library.setdefault(name, LibraryReason.CLANG_BUILTIN.value)
    for name in gnu_builtins:
        library.setdefault(name, LibraryReason.CLANG_GNU_BUILTIN.value)
    for name in GLIBC_NAMES:
        library.setdefault(name, LibraryReason.GLIBC.value)
    return library


def protected_interface(
    units: Mapping[str, UnitAstFacts],
    harness_system: frozenset[str],
    driver_system: frozenset[str],
    unit_gnu_system: frozenset[str] = frozenset(),
    gnu_builtins: frozenset[str] = frozenset(),
    inductive_harness_system: frozenset[str] = frozenset(),
) -> ProtectedInterface:
    library = library_reasons(units, harness_system, driver_system, unit_gnu_system, gnu_builtins, inductive_harness_system)
    declared = frozenset().union(*(facts.protected_declared for facts in units.values()))
    for name in declared:
        if RESERVED_IDENTIFIER_RE.match(name):
            library.setdefault(name, LibraryReason.RESERVED.value)
    declared_in: dict[str, str] = {}
    for facts in units.values():
        for name, file in facts.protected_declared_in.items():
            declared_in.setdefault(name, file)
    return ProtectedInterface(
        project_api=frozenset(declared - library.keys()),
        library=library,
        header_declared=frozenset(declared),
        declared_in=declared_in,
    )


def _implementation_name(name: str, library: Mapping[str, str]) -> bool:
    if not RESERVED_IDENTIFIER_RE.match(name):
        return False
    return library.get(name, LibraryReason.RESERVED.value) == LibraryReason.RESERVED.value


def _header_use(reference: Reference, declared_in_editable_text: bool) -> bool:
    if reference.origin is not CodeOrigin.PROTECTED_HEADER:
        return False
    if reference.declaration_kind == FUNCTION_DECL:
        return reference.spelled_call
    return not declared_in_editable_text


def header_called(facts: UnitAstFacts) -> frozenset[str]:
    called: set[str] = set()
    for name, references in facts.references.items():
        counted = [reference for reference in references if reference.origin is not CodeOrigin.SYSTEM]
        declared_in_editable_text = name in facts.editable_declared
        if counted and all(_header_use(reference, declared_in_editable_text) for reference in counted):
            called.add(name)
    return frozenset(called)


def unit_interface(
    interface: ProtectedInterface,
    facts: UnitAstFacts,
    native_definitions: Mapping[str, frozenset[str]],
    native_replaceable: Mapping[str, frozenset[str]],
) -> SymbolInterface:
    return SymbolInterface(
        interface.project_api,
        interface.library,
        header_called(facts),
        interface.header_declared,
        interface.declared_in,
        native_definitions,
        native_replaceable,
        facts.inline_file_local_use,
        facts.editable_defined,
        facts.protected_defined_in,
    )


def _header_origin(name: str, interface: SymbolInterface) -> str:
    if name in interface.header_declared:
        return f"{interface.declared_in.get(name, 'a protected header')} declares"
    return ("protected-header code (a macro or a static inline function) calls and no protected header declares at "
            "file scope")


def _undefined_natively_problem(name: str, interface: SymbolInterface) -> Problem | None:
    missing = sorted(driver for driver, defined in interface.native_definitions.items() if name not in defined)
    if not missing:
        return None
    drivers = " or ".join(missing)
    lead = (f"imports '{name}', which {_header_origin(name, interface)}, but neither another editable file nor "
            f"{drivers} defines it, so the native program that links the editable code with {drivers} would take "
            f"'{name}' from a system library (the C library, the sanitizer runtime) that the project never named")
    if _implementation_name(name, interface.library):
        return Problem("DANGEROUS_IMPORT", (f"{lead}. An edit of the editable files can stop using the protected "
                       "header's macro or static inline helper that calls it (a reserved name may not be defined in "
                       f"editable code); otherwise {PROTECTED_CHANGE}: define it in {drivers}, and in the verification "
                       "harness so that CBMC has a body for it"))
    return Problem("DANGEROUS_IMPORT", (f"{lead}. An edit of the editable files can define it in an editable file, if "
                   f"it is meant as project code (it is not a library or reserved name); otherwise {PROTECTED_CHANGE}: "
                   f"define it in {drivers}"))


def _import_problem(
    name: str, nm_type: str, interface: SymbolInterface | None, defined_elsewhere: set[str]
) -> Problem | None:
    if nm_type in WEAK_UNDEFINED_TYPES:
        return Problem("DANGEROUS_IMPORT", (f"weak undefined reference to '{name}': it resolves differently under "
                       "the verifier and natively (e.g. __VERIFIER_assume)"))
    if name in TERMINATION_NAMES:
        return Problem("TERMINATION", (f"imports '{name}': termination / non-local control flow is not allowed "
                       "(CBMC prunes such paths; native tests can fake success)"))
    if is_verifier_hook(name):
        return Problem("CPROVER_BUILTIN", f"imports verifier hook '{name}'")
    if is_dangerous_import(name):
        return Problem("DANGEROUS_IMPORT", f"imports '{name}' (process/network/loader/thread/sanitizer API)")
    if name in defined_elsewhere or name in ALLOWED_IMPORTS or COMPILER_RT_ARITHMETIC_HELPER_RE.match(name):
        return None
    if interface is None:
        return None
    if name in interface.header_called and not _implementation_name(name, interface.library):
        return None
    if name in interface.project_api or name in interface.header_called:
        return _undefined_natively_problem(name, interface)
    if name in interface.header_declared:
        return Problem("DANGEROUS_IMPORT", (f"imports '{name}': a protected header declares it, but it is a library "
                       f"name ({interface.library.get(name, LibraryReason.C_LIBRARY.value)}) that is not on the "
                       "allowlist of library functions, so a protected-header declaration does not admit it. An edit "
                       "of the editable files alone can only call an allowed function instead; otherwise "
                       f"{PROTECTED_CHANGE}: {_approved_library_call(name)}, or, if the name is meant to be a project "
                       "function, rename it in the protected header, the harness and the test driver; "
                       f"{ALLOWED_LIBRARY_NAMES}"))
    wrapped = _approved_library_call(name) if name in interface.library else "declare the project function in a protected header"
    return Problem("DANGEROUS_IMPORT", (f"imports '{name}', which is not on the allowlist of library functions and "
                   "which no protected header declares (other than library names) or calls from its own macros or static "
                   "inline helpers. An edit of the editable files alone can only call an allowed function, a static "
                   "helper or a non-library function a protected header declares; otherwise "
                   f"{PROTECTED_CHANGE}: {wrapped}; {ALLOWED_LIBRARY_NAMES}"))


def _approved_library_call(name: str) -> str:
    call = "call the library function only from a protected header's own macro or static inline helper"
    if name in CBMC_LIBRARY_MODELS:
        return call
    return (f"{call}, and for the cbmc gate define '{name}' in the verification harness, because CBMC "
            f"{CBMC_LIBRARY_MODELS_VERSION} has no model of it: that body becomes part of the approved specification, and "
            "the verdict is only as good as it")


def _ctype_violation(name: str, rel: str, src: CSource | None) -> PolicyViolation:
    lines = {function: first_mention_line(src, function) for function in CTYPE_TABLE_FUNCTIONS[name]}
    used = [function for function, line in lines.items() if line is not None]
    use = f"This file uses {', '.join(used)}" if used else "This file reaches it through a protected header"
    first = min((line for line in lines.values() if line is not None), default=None)
    return violation("DANGEROUS_IMPORT", CTYPE_PROBLEM.format(name=name, use=use), rel, first)


def _replaced_driver_definition(name: str, target: str, interface: SymbolInterface) -> Problem | None:
    drivers = sorted(driver for driver, replaceable in interface.native_replaceable.items() if name in replaceable)
    if not drivers:
        return None
    editable_fix = "cannot fix it;" if name == target else "can remove the definition; otherwise"
    return Problem("SYMBOL_OVERRIDE", (f"defines external symbol '{name}', which {' and '.join(drivers)} defines as a weak "
                   "or common symbol: the linker takes the editable definition instead of the approved one, so the driver "
                   f"could compare the editable code with itself. An edit of the editable files {editable_fix} "
                   f"{PROTECTED_CHANGE}: remove the weak or common definition from the driver, or rename it there (an "
                   "object of a header that both files include can be declared extern in the header)"))


def _header_inline_problem(name: str, interface: SymbolInterface) -> Problem | None:
    used = interface.inline_file_local_use.get(name)
    if used is None:
        return None
    return Problem("SYMBOL_OVERRIDE", (f"emits the external definition of '{name}', an inline function of a protected "
                   f"header whose body reaches '{used}', a file-local name that this editable file declares, that is or "
                   "holds a non-const object, or whose origin or const Lean C cannot tell (a name built with ##, const "
                   f"only through a typedef): a call of '{name}' in the test driver can bind to this copy and use this "
                   f"file's '{used}' instead of the driver's own. An edit of the editable files can stop emitting it (no "
                   f"extern declaration of '{name}'); otherwise {PROTECTED_CHANGE}: make '{name}' static inline, or, if "
                   f"'{used}' is an object, declare it const (a table of pointers: const char *const {used}[])"))


def _definition_problem(name: str, nm_type: str, target: str, interface: SymbolInterface | None) -> Problem | None:
    if nm_type in WEAK_DEFINITION_TYPES:
        return Problem("SYMBOL_OVERRIDE", f"weak definition of '{name}' is not allowed")
    if nm_type in INDIRECT_FUNCTION_TYPES:
        return Problem("SYMBOL_OVERRIDE", f"indirect function (ifunc) '{name}' is not allowed")
    why = forbidden_definition(name)
    if why:
        return Problem("SYMBOL_OVERRIDE", f"defines external symbol {name}: {why}")
    if interface is None:
        return None
    bound_elsewhere = _replaced_driver_definition(name, target, interface) or _header_inline_problem(name, interface)
    if bound_elsewhere is not None:
        return bound_elsewhere
    if name == target and name in interface.library:
        return Problem("SYMBOL_OVERRIDE", (f"defines the target '{name}', which is a library name "
                       f"({interface.library[name]}): trusted code (the harness, CBMC's library models, the inline "
                       "functions of system headers) may call the library function by this name and would then run "
                       "the editable body, so the harness could check the target against itself. An edit of the "
                       f"editable files cannot fix it; {PROTECTED_CHANGE}: rename the target in the spec, the "
                       "protected header, the harness and the test driver"))
    if name == target:
        return None
    if name in interface.library and name in interface.header_declared:
        return Problem("SYMBOL_OVERRIDE", (f"defines external symbol '{name}', which is a library name "
                       f"({interface.library[name]}): the definition would replace the library function for the "
                       "harness, the tests and CBMC. A protected header declares this name, so the definition cannot "
                       f"be made static and an edit of the editable files cannot fix it; {PROTECTED_CHANGE}: rename "
                       "the function in the protected header, the harness and the test driver"))
    if name in interface.library:
        return Problem("SYMBOL_OVERRIDE", (f"defines external symbol '{name}', which is a library name "
                       f"({interface.library[name]}): the definition would replace the library function for the "
                       "harness, the tests and CBMC; rename it, or make it static"))
    if name not in interface.project_api:
        return Problem("SYMBOL_OVERRIDE", (f"defines external symbol '{name}', which no protected header declares "
                       "(only file-scope declarations with external linkage count: not macros, static or static "
                       "inline helpers, struct members or parameters); make it static, or declare it in a protected "
                       "header"))
    return None


def _forbidden_function_definitions(rel: str, interface: SymbolInterface, src: CSource | None) -> list[PolicyViolation]:
    editable = [
        violation("SYMBOL_OVERRIDE", f"defines function {name}(): {why}", rel, first_mention_line(src, name))
        for name in sorted(interface.editable_defined)
        if (why := forbidden_definition(name))
    ]
    protected = [
        violation("TOOL_DIVERGENCE", COMPILER_BUILTIN_BODY.format(name=name), file, None)
        for name, file in sorted(interface.protected_defined_in.items())
        if name.startswith(COMPILER_BUILTIN_PREFIX)
    ]
    return editable + protected


def check_object_symbols(
    spec: Spec,
    rel: str,
    symbols: list[tuple[str, str]],
    *,
    interface: SymbolInterface | None,
    defined_elsewhere: set[str],
    src: CSource | None = None,
) -> list[PolicyViolation]:
    out: list[PolicyViolation] = []
    for name, nm_type in symbols:
        if nm_type in UNDEFINED_TYPES:
            problem = _import_problem(name, nm_type, interface, defined_elsewhere)
        elif has_external_linkage(nm_type):
            problem = _definition_problem(name, nm_type, spec.target.function, interface)
        else:
            continue
        if problem is None:
            continue
        if problem.rule == "DANGEROUS_IMPORT" and name in CTYPE_TABLE_FUNCTIONS:
            out.append(_ctype_violation(name, rel, src))
        else:
            out.append(violation(problem.rule, problem.message, rel, first_mention_line(src, name)))
    return out if interface is None else out + _forbidden_function_definitions(rel, interface, src)
