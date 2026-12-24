from __future__ import annotations

__all__ = ["ACCEPTED_CONTRACTS", "COMPARED_CONTRACTS", "CONTRACTS_SILENT_ABOUT_ERRNO", "CONTRACTS_WITHOUT_A_RESULT"]

CONTRACTS_WITHOUT_A_RESULT: frozenset[str] = frozenset(
    {"__FC_assert", "abort", "exit", "fprintf", "fputc", "fputs", "printf", "putc", "putchar", "puts"}
)
COMPARED_CONTRACTS: frozenset[str] = frozenset(
    {
        "__finite", "__finitef", "__fc_isinf", "__fc_isinff",
        "abs", "bzero", "calloc", "fabs", "fabsf", "free", "labs", "llabs", "malloc",
        "isalnum", "isalpha", "isblank", "iscntrl", "isdigit", "isgraph", "islower", "isprint", "ispunct", "isspace", "isupper", "isxdigit",
        "tolower", "toupper",
        "memcmp", "memcpy", "memmove", "memset", "strcat", "strchr", "strcmp", "strcpy", "strlen", "strncat", "strncmp", "strncpy",
        "strnlen", "strrchr", "strstr",
    }
)
ACCEPTED_CONTRACTS: frozenset[str] = COMPARED_CONTRACTS | CONTRACTS_WITHOUT_A_RESULT
CONTRACTS_SILENT_ABOUT_ERRNO: frozenset[str] = frozenset(
    {"calloc", "fprintf", "fputc", "fputs", "malloc", "printf", "putc", "putchar", "puts"}
)
