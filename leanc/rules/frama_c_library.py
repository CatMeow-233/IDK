from __future__ import annotations

__all__ = ["CONTRACTS_SILENT_ABOUT_ERRNO", "COMPARED_CONTRACTS"]

CONTRACTS_SILENT_ABOUT_ERRNO: frozenset[str] = frozenset(
    {"calloc", "fprintf", "fputc", "fputs", "malloc", "printf", "putc", "putchar", "puts"}
)
COMPARED_CONTRACTS: frozenset[str] = CONTRACTS_SILENT_ABOUT_ERRNO | frozenset(
    {
        "__FC_assert", "__finite", "__finitef", "__fc_isinf", "__fc_isinff",
        "abort", "abs", "bzero", "exit", "fabs", "fabsf", "free", "labs", "llabs",
        "isalnum", "isalpha", "isblank", "iscntrl", "isdigit", "isgraph", "islower", "isprint", "ispunct", "isspace", "isupper", "isxdigit",
        "tolower", "toupper",
        "memcmp", "memcpy", "memmove", "memset", "strcat", "strchr", "strcmp", "strcpy", "strlen", "strncat", "strncmp", "strncpy",
        "strnlen", "strrchr", "strstr",
    }
)
