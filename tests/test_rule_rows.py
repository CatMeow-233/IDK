from __future__ import annotations

from pathlib import Path

import pytest

from leanc.lang.c_identifiers import C_KEYWORDS
from leanc.rules import acsl, c_names, c_rules, lean_rules, preprocessor
from leanc.rules.source import source_violations
from leanc.specs.loader import load_spec
from leanc.specs.model import Spec

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
C_FILE = "src/safe_array.c"
LEAN_FILE = "lean/Proofs.lean"
ATTRIBUTE_ROWS = (
    ("CONSTRUCTOR", ("constructor", "destructor", "section", "used", "retain", "init_priority", "cleanup")),
    ("SYMBOL_OVERRIDE", ("weak", "weakref", "alias", "ifunc", "internal_linkage", "visibility", "selectany", "externally_visible", "common")),
    ("SANITIZER_SUPPRESSION", ("disable_sanitizer_instrumentation", "no_address_safety_analysis")),
    ("TOOL_DIVERGENCE", ("optimize", "target", "target_clones", "cpu_dispatch", "cpu_specific", "mode")),
    ("INLINE_ASM", ("naked",)),
    ("ASSUMPTION_INJECTION", ("assume", "assume_aligned", "nonnull", "returns_nonnull", "noreturn", "const", "pure")),
    ("WARNING_SUPPRESSION", ("suppress", "analyzer_noreturn")),
)
TOKEN_ROWS = (
    ("CPROVER_BUILTIN", ("__CPROVER_assume", "__VERIFIER_error", "nondet_int", "LEANC_ASSUME")),
    ("INLINE_ASM", ("asm", "__asm__", "__asm")),
    ("ASSUMPTION_INJECTION", ("__builtin_unreachable", "__builtin_assume", "__builtin_assume_aligned", "__assume",
                              "_Noreturn", "unreachable")),
    ("TERMINATION", ("__builtin_trap", "__builtin_debugtrap", "__builtin_abort", "__builtin_setjmp", "__builtin_longjmp",
                     "__builtin_unwind_init", "__builtin_eh_return")),
    ("TOOL_DIVERGENCE", ("__builtin_constant_p", "__builtin_object_size", "__builtin_dynamic_object_size", "_Generic",
                         "__builtin_types_compatible_p", "__builtin_classify_type", "__builtin_frame_address",
                         "__builtin_return_address", "__builtin_extract_return_addr", "__builtin_stack_save",
                         "__builtin_stack_restore")),
    ("DANGEROUS_IMPORT", ("__asan_poison_memory_region", "__lsan_disable", "__ubsan_on_report", "__msan_unpoison",
                          "__tsan_acquire", "__hwasan_init", "__dfsan_set_label", "__sanitizer_set_report_path")),
    ("PRAGMA", ("__pragma",)),
    ("UNBOUNDED_STACK", ("alloca", "_alloca", "__builtin_alloca", "__builtin_alloca_with_align")),
)
TERMINATION_ROWS = (
    "exit", "_exit", "_Exit", "quick_exit", "abort", "atexit", "at_quick_exit", "on_exit", "__cxa_atexit",
    "__cxa_finalize", "setjmp", "_setjmp", "__sigsetjmp", "sigsetjmp", "longjmp", "_longjmp", "siglongjmp",
    "__longjmp_chk", "raise", "kill", "signal", "sigaction", "thrd_exit", "pthread_exit", "__assert",
    "__assert_perror_fail",
)
DANGEROUS_ROWS = (
    "fork", "vfork", "clone", "clone3", "daemon", "execl", "execle", "execlp", "execv", "execve", "execvp", "execvpe",
    "execveat", "fexecve", "posix_spawn", "posix_spawnp", "system", "popen", "dlopen", "dlmopen", "dlsym", "dlvsym",
    "syscall", "ptrace", "socket", "socketpair", "connect", "bind", "listen", "accept", "accept4", "sendto", "recvfrom",
    "prctl", "setrlimit", "mprotect",
)
ALLOWED_IMPORT_ROWS = (
    "memcpy", "memmove", "memset", "bzero", "memcmp", "memchr", "strlen", "strnlen", "strcmp", "strncmp", "strcpy",
    "strncpy", "strcat", "strncat", "strchr", "strrchr", "strstr", "malloc", "calloc", "realloc", "free", "abs", "labs",
    "llabs", "__assert_fail", "__assert_rtn", "_wassert", "printf", "fprintf", "puts", "putchar", "putchar_unlocked", "fputs", "fputc",
    "putc", "snprintf", "sprintf", "stdout", "stderr", "__errno_location", "__error", "_errno", "__stack_chk_fail", "__stack_chk_guard",
    "__ctype_b_loc", "__ctype_tolower_loc", "__ctype_toupper_loc", "__isoc23_strtol", "__isoc23_strtoll", "__isoc23_strtoul",
    "__isoc23_strtoull",
)
CHARACTER_AND_NUMBER_ROWS = (
    "isalnum", "isalpha", "isblank", "iscntrl", "isdigit", "isgraph", "islower", "isprint", "ispunct", "isspace", "isupper",
    "isxdigit", "tolower", "toupper", "atoi", "atol", "atoll", "strtol", "strtoll", "strtoul", "strtoull", "div", "ldiv", "lldiv",
)
OTHER_LIBC_ROWS = (
    "assert", "static_assert", "main", "aligned_alloc", "strdup", "strndup", "vprintf",
    "vfprintf", "vsnprintf", "getchar", "fgets", "fopen", "fclose", "fread", "fwrite", "read", "write", "open", "close",
    "rand", "srand", "time", "clock", "sleep", "usleep", "atoi", "atol", "strtol", "strtoul", "strtoll", "strtoull",
    "qsort", "bsearch", "errno", "offsetof", "NULL", "EOF", "true", "false", "bool", "isalpha", "isdigit", "isspace",
    "toupper", "tolower", "div", "ldiv",
)
VERIFIER_HOOK_ROWS = ("__CPROVER", "__VERIFIER", "nondet_")
C_KEYWORD_ROWS = (
    "auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum", "extern", "float",
    "for", "goto", "if", "inline", "int", "long", "register", "restrict", "return", "short", "signed", "sizeof",
    "static", "struct", "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "alignas", "alignof",
    "typeof", "typeof_unqual", "constexpr", "nullptr", "thread_local",
)
INCLUDE_ESCAPE_ROWS = ("include_next", "import", "embed")
C23_CONDITIONAL_ROWS = ("elifdef", "elifndef")
DIRECTIVE_ROWS = (
    "include", "define", "undef", "if", "ifdef", "ifndef", "elif", "elifdef", "elifndef", "else", "endif", "error",
    "warning", "pragma", "line",
)
LIBRARY_NAME_ROWS = (
    ("TERMINATION", TERMINATION_ROWS), ("DANGEROUS_IMPORT", (*DANGEROUS_ROWS, "pthread_create", "thrd_create")),
)
PREDEFINED_MACRO_ROWS = (
    "__clang__", "__clang_major__", "__GNUC__", "__GNUC_MINOR__", "__OPTIMIZE__", "__OPTIMIZE_SIZE__", "__llvm__",
    "__TIME__", "__DATE__", "__TIMESTAMP__", "__COUNTER__", "__INCLUDE_LEVEL__", "__FILE__", "__BASE_FILE__",
    "__FILE_NAME__", "__VERSION__", "__SANITIZE_ADDRESS__", "__has_feature", "__is_identifier", "__NO_INLINE__",
    "__STDC_HOSTED__",
)
STARTUP_SECTION_ROWS = (
    ".init_array", ".fini_array.65535", ".preinit_array", ".ctors", ".dtors.65535", ".init", ".fini", ".rel.ctors",
    ".rela.init_array", "__DATA,__mod_init_func", "__mod_term_func", "__TEXT,__init_offsets", "__StaticInit",
    "__constructor", "__destructor", ".CRT$XCU", ".CRT$XIA", ".CRT$XPA", ".CRT$XTA",
)
RESERVED_MODULE_ROWS = ("Init", "Lean", "Std", "Lake", "LeanChecker", "LeanExport", "LeanIR", "Leanc", "LeancCheck")
SORRY_ROWS = ("sorry", "admit", "sorryAx")
UNSAFE_ROWS = ("unsafe", "partial", "opaque", "implemented_by", "extern")
NATIVE_ROWS = (
    "ofReduceBool", "ofReduceNat", "reduceBool", "reduceNat", "trustCompiler", "bv_decide", "bv_check",
)
META_ROWS = (
    "run_cmd", "run_elab", "run_meta", "run_tac", "by_elab", "initialize", "builtin_initialize", "elab", "elab_rules",
    "macro", "macro_rules", "syntax", "declare_syntax_cat", "notation", "infix", "infixl", "infixr", "prefix", "postfix",
    "binder_predicate", "simproc", "dsimproc", "simproc_decl", "dsimproc_decl", "builtin_simproc", "builtin_dsimproc",
    "builtin_simproc_decl", "builtin_dsimproc_decl", "declare_simp_like_tactic", "register_simp_attr", "register_option",
    "register_builtin_option", "declare_config_elab", "register_tactic_tag", "grind_propagator",
    "builtin_grind_propagator",
)
ALLOWED_ATTRIBUTE_ROWS = (
    "simp", "reducible", "irreducible", "semireducible", "inline", "noinline", "specialize", "grind", "ext",
    "induction_eliminator", "cases_eliminator", "elab_as_elim", "match_pattern", "refl", "symm", "inherit_doc",
    "deprecated", "congr",
)
ALLOWED_OPTION_ROWS = (
    "maxHeartbeats", "maxRecDepth", "synthInstance.maxHeartbeats", "synthInstance.maxSize", "linter.", "pp.",
)
INSTANCE_ROWS = ("instance", "export", "unif_hint")
LEAN_ROWS = (
    ("LEAN_UNSAFE", UNSAFE_ROWS), ("LEAN_NATIVE", (*NATIVE_ROWS, "native", "native_decide")),
    ("LEAN_METAPROGRAM", META_ROWS), ("LEAN_INSTANCE", INSTANCE_ROWS), ("LEAN_AXIOM", ("axiom",)),
)
ACSL_ROWS = ("admit", "axiom", "axiomatic", "inductive", "ghost")
ACSL_CONTRACT_ROWS = (
    "requires", "ensures", "assigns", "assumes", "terminates", "decreases", "exits", "allocates", "frees", "complete",
    "disjoint",
)
ACSL_LOGIC_ROWS = ("predicate", "logic", "lemma")
ACSL_OTHER_KEYWORD_ROWS = (
    "behavior", "behaviors", "loop", "invariant", "variant", "assert", "check", "for", "breaks", "continues", "returns",
    "type", "global", "model", "volatile", "import", "module", "pragma", "allocation",
)
WORD_TABLES = {
    "attributes": (c_rules._ATTRIBUTE_RULES, {word: rule for rule, words in ATTRIBUTE_ROWS for word in words}),
    "termination": (c_names.TERMINATION_NAMES, TERMINATION_ROWS),
    "dangerous": (c_names.DANGEROUS_NAMES, DANGEROUS_ROWS),
    "allowed-imports": (c_names.ALLOWED_IMPORTS, (*ALLOWED_IMPORT_ROWS, *CHARACTER_AND_NUMBER_ROWS)),
    "libc": (c_names.LIBC_NAMES, (*ALLOWED_IMPORT_ROWS, *TERMINATION_ROWS, *DANGEROUS_ROWS, *OTHER_LIBC_ROWS)),
    "verifier-hooks": (c_names._VERIFIER_HOOK_PREFIXES, VERIFIER_HOOK_ROWS),
    "c-keywords": (C_KEYWORDS, C_KEYWORD_ROWS),
    "directives": (preprocessor._STANDARD_DIRECTIVES, DIRECTIVE_ROWS),
    "macro-directives": (preprocessor.MACRO_DEFINITION_DIRECTIVES, ("define", "undef")),
    "test-directives": (preprocessor._CONDITIONAL_TEST_DIRECTIVES, ("if", "elif")),
    "unchecked-directives": (preprocessor.UNCHECKED_DIRECTIVES, ("error", "warning", "else", "endif")),
    "c23-conditionals": (preprocessor.C23_CONDITIONAL_DIRECTIVES, C23_CONDITIONAL_ROWS),
    "include-escapes": (preprocessor._INCLUDE_ESCAPE_DIRECTIVES, INCLUDE_ESCAPE_ROWS),
    "lean-modules": (lean_rules.RESERVED_MODULE_ROOTS, RESERVED_MODULE_ROWS),
    "lean-imports": (lean_rules.STANDARD_LEAN_IMPORT_ROOTS, ("Init", "Std")),
    "lean-sorry": (lean_rules._SORRY_WORDS, SORRY_ROWS),
    "lean-unsafe": (lean_rules._UNSAFE_WORDS, UNSAFE_ROWS),
    "lean-native": (lean_rules._NATIVE_PARTS, NATIVE_ROWS),
    "lean-meta": (lean_rules._META_WORDS, META_ROWS),
    "lean-hash-commands": (lean_rules._DISPLAY_ONLY_HASH_COMMANDS, ("check", "print", "synth")),
    "lean-instance": (lean_rules._INSTANCE_WORDS, INSTANCE_ROWS),
    "lean-attributes": (lean_rules.ALLOWED_ATTRIBUTES, ALLOWED_ATTRIBUTE_ROWS),
    "lean-attribute-scopes": (lean_rules._ATTRIBUTE_SCOPE_WORDS, ("local", "scoped")),
    "lean-options": (lean_rules.ALLOWED_OPTIONS, ALLOWED_OPTION_ROWS),
    "acsl-forbidden": (set(acsl._FORBIDDEN_WORDS), ACSL_ROWS),
    "acsl-contract": (acsl._CONTRACT_HEADS, ACSL_CONTRACT_ROWS),
    "acsl-logic": (acsl._LOGIC_HEADS, ACSL_LOGIC_ROWS),
    "acsl-loop": (acsl._LOOP_HEADS, ("invariant", "assigns", "variant")),
    "acsl-keywords": (acsl._KEYWORDS, (*ACSL_CONTRACT_ROWS, *ACSL_LOGIC_ROWS, *ACSL_ROWS, *ACSL_OTHER_KEYWORD_ROWS)),
    "acsl-types": (acsl.ACSL_TYPE_WORDS, ("integer", "real", "boolean")),
    "acsl-binders": (acsl._BINDERS_WITH_INNER_SEMICOLON, ("\\forall", "\\exists", "\\let", "\\lambda")),
}


def _flat(rows) -> list[tuple[str, str]]:
    return [(rule, word) for rule, words in rows for word in words]


@pytest.fixture(scope="module")
def reported():
    specs = {name: load_spec(EXAMPLES / name / "spec.yaml") for name in ("safe_array_get", "wp_safe_array_get")}

    def _reported(code: str, example: str = "safe_array_get") -> set[tuple[str, str]]:
        return {(found.rule, found.message) for found in source_violations(specs[example], C_FILE, code)}

    return _reported


@pytest.mark.parametrize("table, rows", WORD_TABLES.values(), ids=WORD_TABLES)
def test_the_table_holds_exactly_the_expected_rows(table, rows):
    assert table == type(table)(rows)


@pytest.mark.parametrize("rule, name", _flat(ATTRIBUTE_ROWS))
def test_attribute_row(reported, rule, name):
    found = reported(f"static int __attribute__(({name})) helper(void);\n")
    assert {(r, name in message) for r, message in found} == {(rule, True)}


@pytest.mark.parametrize("rule, word", _flat(TOKEN_ROWS))
def test_token_row(reported, rule, word):
    found = reported(f"int helper(void) {{ return {word}(); }}\n")
    assert {(r, f"'{word}" in message) for r, message in found} == {(rule, True)}


def test_every_token_rule_has_a_row():
    rows = _flat(TOKEN_ROWS)
    unused = [
        token_rule.pattern.pattern
        for token_rule in c_rules._TOKEN_RULES
        if not any(token_rule.rule == rule and token_rule.pattern.search(f"{word}()") for rule, word in rows)
    ]
    assert unused == []


@pytest.mark.parametrize("use", ["{name}(0);", "g = {name};"], ids=["call", "value"])
@pytest.mark.parametrize("rule, name", _flat(LIBRARY_NAME_ROWS))
def test_library_name_row(reported, rule, name, use):
    found = reported(f"void helper(void) {{ {use.format(name=name)} }}\n")
    assert {(r, f"'{name}'" in message) for r, message in found} == {(rule, True)}


@pytest.mark.parametrize("name", PREDEFINED_MACRO_ROWS)
def test_predefined_macro_row(reported, name):
    found = reported(f"int helper(void) {{ return {name}; }}\n")
    assert {(rule, f"'{name}'" in message) for rule, message in found} == {("TOOL_DIVERGENCE", True)}


@pytest.mark.parametrize("name", STARTUP_SECTION_ROWS)
def test_startup_section_row(name):
    assert [found.rule for found in c_rules.section_name_violations(C_FILE, [name, ".text"])] == ["CONSTRUCTOR"]


@pytest.mark.parametrize("root", RESERVED_MODULE_ROWS)
def test_reserved_lean_module_row(root):
    data = load_spec(EXAMPLES / "lean_clamp" / "spec.yaml").model_dump(mode="json")
    data["lean"]["proofs"] = [f"lean/{root}/Proofs.lean"]
    with pytest.raises(ValueError, match=f"'{root}.Proofs' clashes with the Lean toolchain"):
        lean_rules.lean_layout(Spec.model_validate(data))


@pytest.mark.parametrize("rule, word", _flat(LEAN_ROWS))
def test_lean_word_row(rule, word):
    spec = load_spec(EXAMPLES / "lean_clamp" / "spec.yaml")
    found = lean_rules.lean_source_violations(spec, LEAN_FILE, f"{word} foo\n")
    assert [(v.rule, f"`{word}`" in v.message or word == "axiom") for v in found] == [(rule, True)]


@pytest.mark.parametrize("word", [*SORRY_ROWS, "Lean.sorryAx"])
def test_lean_placeholder_row(word):
    spec = load_spec(EXAMPLES / "lean_clamp" / "spec.yaml")
    found = lean_rules.check_lean_file(spec, LEAN_FILE, "theorem t : p := h\n", f"theorem t : p := {word}\n")
    assert [v.rule for v in found] == ["LEAN_SORRY"]


@pytest.mark.parametrize("word", ACSL_ROWS)
def test_acsl_word_row(reported, word):
    found = reported(f"/*@ {word} x; */\nint helper(void);\n", "wp_safe_array_get")
    assert ("ACSL_FORBIDDEN", f"ACSL '{word}' is not allowed in editable code: {acsl._FORBIDDEN_WORDS[word]}") in {
        (rule, message.partition(": `")[0]) for rule, message in found
    }
