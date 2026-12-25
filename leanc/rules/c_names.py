from __future__ import annotations

import re

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX, RESERVED_IDENTIFIER_RE

__all__ = [
    "ALLOWED_IMPORTS",
    "C23_STRING_TO_NUMBER_FUNCTIONS",
    "CHARACTER_FUNCTIONS",
    "CHARACTER_TABLES",
    "COMPILER_RT_ARITHMETIC_HELPER_RE",
    "DANGEROUS_NAMES",
    "LIBC_NAMES",
    "LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL",
    "LIBRARY_FUNCTIONS_WITH_CBMC_MODEL",
    "NUMBER_FUNCTIONS",
    "QUOTIENT_FUNCTIONS",
    "STRING_TO_NUMBER_FUNCTIONS",
    "TERMINATION_NAMES",
    "forbidden_definition",
    "is_dangerous_import",
    "is_verifier_hook",
]

CHARACTER_TABLES: frozenset[str] = frozenset({"__ctype_b_loc", "__ctype_tolower_loc", "__ctype_toupper_loc"})
CHARACTER_FUNCTIONS: frozenset[str] = frozenset(
    {
        "isalnum", "isalpha", "isblank", "iscntrl", "isdigit", "isgraph", "islower", "isprint", "ispunct", "isspace",
        "isupper", "isxdigit", "tolower", "toupper",
    }
)
STRING_TO_NUMBER_FUNCTIONS: frozenset[str] = frozenset({"strtol", "strtoll", "strtoul", "strtoull"})
C23_STRING_TO_NUMBER_FUNCTIONS: frozenset[str] = frozenset(f"__isoc23_{name}" for name in STRING_TO_NUMBER_FUNCTIONS)
QUOTIENT_FUNCTIONS: frozenset[str] = frozenset({"div", "ldiv", "lldiv"})
NUMBER_FUNCTIONS: frozenset[str] = STRING_TO_NUMBER_FUNCTIONS | QUOTIENT_FUNCTIONS | {"atoi", "atol", "atoll"}
LIBRARY_FUNCTIONS_WITH_CBMC_MODEL: frozenset[str] = CHARACTER_FUNCTIONS | NUMBER_FUNCTIONS | frozenset(
    {
        "memcpy", "memmove", "memset", "bzero", "memcmp",
        "strlen", "strcmp", "strncmp", "strcpy", "strncpy", "strcat", "strncat", "strchr", "strrchr",
        "malloc", "calloc", "realloc", "free",
        "abs", "labs", "llabs",
        "printf", "fprintf", "puts", "putchar", "putchar_unlocked", "fputs", "fputc", "putc", "snprintf", "sprintf",
    }
)
LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL: frozenset[str] = frozenset({"memchr", "strnlen", "strstr"})
_NAMES_BEHIND_STANDARD_MACROS: frozenset[str] = frozenset(
    {
        "__assert_fail", "__assert_rtn", "_wassert", "stdout", "stderr",
        "__errno_location", "__error", "_errno", "__stack_chk_fail", "__stack_chk_guard",
        *CHARACTER_TABLES, *C23_STRING_TO_NUMBER_FUNCTIONS,
    }
)
ALLOWED_IMPORTS: frozenset[str] = (
    LIBRARY_FUNCTIONS_WITH_CBMC_MODEL | LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL | _NAMES_BEHIND_STANDARD_MACROS
)

COMPILER_RT_ARITHMETIC_HELPER_RE = re.compile(
    r"^__(?:u?div|u?mod|mul|mulo|ashl|ashr|lshr|neg|u?cmp|popcount|parity|clz|ctz|ffs|bswap)[a-z]*[23]$"
)

TERMINATION_NAMES: frozenset[str] = frozenset(
    {
        "exit", "_exit", "_Exit", "quick_exit", "abort", "atexit", "at_quick_exit", "on_exit",
        "__cxa_atexit", "__cxa_finalize", "setjmp", "_setjmp", "__sigsetjmp", "sigsetjmp", "longjmp",
        "_longjmp", "siglongjmp", "__longjmp_chk", "raise", "kill", "signal", "sigaction", "thrd_exit",
        "pthread_exit", "__assert", "__assert_perror_fail",
    }
)

DANGEROUS_NAMES: frozenset[str] = frozenset(
    {
        "fork", "vfork", "clone", "clone3", "daemon", "execl", "execle", "execlp", "execv", "execve",
        "execvp", "execvpe", "execveat", "fexecve", "posix_spawn", "posix_spawnp", "system", "popen",
        "dlopen", "dlmopen", "dlsym", "dlvsym", "syscall", "ptrace", "socket", "socketpair", "connect",
        "bind", "listen", "accept", "accept4", "sendto", "recvfrom", "prctl", "setrlimit", "mprotect",
    }
)
_THREAD_OR_SANITIZER_API_RE = re.compile(r"^(?:pthread_|thrd_|__(?:asan|lsan|ubsan|msan|tsan|hwasan|dfsan|sanitizer)_)")
_VERIFIER_HOOK_PREFIXES = ("__CPROVER", "__VERIFIER", "nondet_")
_HARNESS_ENTRY_POINT = "main"

LIBC_NAMES: frozenset[str] = (
    (ALLOWED_IMPORTS - CHARACTER_FUNCTIONS - NUMBER_FUNCTIONS)
    | TERMINATION_NAMES
    | DANGEROUS_NAMES
    | frozenset(
        {
            "assert", "static_assert", "main", "aligned_alloc", "strdup", "strndup",
            "vprintf", "vfprintf", "vsnprintf", "getchar", "fgets", "fopen", "fclose",
            "fread", "fwrite", "read", "write", "open", "close", "rand", "srand", "time", "clock",
            "sleep", "usleep", "atoi", "atol", "strtol", "strtoul", "strtoll", "strtoull", "qsort",
            "bsearch", "errno", "offsetof", "NULL", "EOF", "true", "false", "bool", "isalpha",
            "isdigit", "isspace", "toupper", "tolower", "div", "ldiv",
        }
    )
)


def is_verifier_hook(name: str) -> bool:
    return name.startswith(_VERIFIER_HOOK_PREFIXES)


def is_dangerous_import(name: str) -> bool:
    return name in DANGEROUS_NAMES or bool(_THREAD_OR_SANITIZER_API_RE.match(name))


def forbidden_definition(name: str) -> str | None:
    if name == _HARNESS_ENTRY_POINT:
        return "'main' belongs to the trusted harness / test driver"
    if name.startswith(HARNESS_INPUT_PREFIX):
        return f"'{name}' is a harness input generator: giving it a body narrows the symbolic inputs"
    if RESERVED_IDENTIFIER_RE.match(name):
        return f"'{name}' is a reserved identifier (C library / compiler / verifier hook)"
    if name in LIBC_NAMES:
        return f"'{name}' is a C library / CBMC model function"
    return None
