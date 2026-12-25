from __future__ import annotations

import re
from collections.abc import Collection

from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, CHARACTER_FUNCTIONS, NUMBER_FUNCTIONS, QUOTIENT_FUNCTIONS
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS

__all__ = [
    "BYTE_ARRAY_BUILT_INS",
    "CHARACTER_TABLE",
    "ERRNO_FUNCTION",
    "FLOATING_FUNCTIONS",
    "FORMAT_ARGUMENT",
    "HAVOC_SLICE",
    "LOCALE_CHANGERS",
    "LOST_STORE",
    "MEASURED_MODELS",
    "MEMORY_READERS",
    "MEMORY_WRITERS",
    "MODELS_OF_THE_C_LOCALE",
    "MOVING_ALLOCATOR",
    "OWN_ALLOCATORS",
    "OWN_MODELS",
    "STRING_CONVERSION",
    "consumed_arguments",
    "own_models",
    "refused_models",
]

ERRNO_FUNCTION = "__errno_location"
CHARACTER_TABLE = "__ctype_b_loc"
MOVING_ALLOCATOR = "realloc"
MODEL_CALLED_BY = {"bzero": "memset", MOVING_ALLOCATOR: "malloc"}
HAVOC_SLICE = "__CPROVER_havoc_slice"
LOST_STORE = "no known object behind the pointer that a memory function writes through"
BYTE_ARRAY_BUILT_INS: frozenset[str] = frozenset({"__CPROVER_array_copy", "__CPROVER_array_replace", "__CPROVER_array_set"})
FORMAT_ARGUMENT = {"printf": 0, "fprintf": 1}
MEMORY_WRITERS: frozenset[str] = frozenset({"memcpy", "memmove", "memset", "__builtin_memset", HAVOC_SLICE})
MEMORY_READERS: frozenset[str] = frozenset({"memcpy", "memmove", MOVING_ALLOCATOR})
OWN_ALLOCATORS: frozenset[str] = frozenset({"malloc", "calloc"})
OWN_MODELS: frozenset[str] = frozenset(
    {
        "strcmp", "strncmp", "strcasecmp", "strncasecmp", "memcmp", "strncat", MOVING_ALLOCATOR, "putchar", "puts",
        "fputs", "__atomic_test_and_set", *FORMAT_ARGUMENT, *OWN_ALLOCATORS, *MEMORY_WRITERS,
        CHARACTER_TABLE, *CHARACTER_FUNCTIONS, *NUMBER_FUNCTIONS, *C23_STRING_TO_NUMBER_FUNCTIONS,
    }
)
MODELS_OF_THE_C_LOCALE: frozenset[str] = frozenset(
    {
        "strcasecmp", "strncasecmp", CHARACTER_TABLE, *CHARACTER_FUNCTIONS, *(NUMBER_FUNCTIONS - QUOTIENT_FUNCTIONS),
        *C23_STRING_TO_NUMBER_FUNCTIONS,
    }
)
LOCALE_CHANGERS: frozenset[str] = frozenset({"setlocale", "uselocale", "__uselocale"})
FLOATING_FUNCTIONS: frozenset[str] = frozenset({"fabs", "fabsf", "fabsl", "copysign", "copysignf", "copysignl"})
MEASURED_MODELS: frozenset[str] = frozenset(
    {
        "free", "bzero",
        "strlen", "strcpy", "strncpy", "strcat", "strchr", "strrchr",
        "abs", "labs", "llabs", "htonl", "htons", "ntohl", "ntohs",
        *FLOATING_FUNCTIONS, "__builtin_fabs", "__builtin_fabsf", "__builtin_fabsl",
        "__builtin_inff", "__builtin_infl", "__builtin_huge_val", "__builtin_huge_valf",
        "__builtin_huge_vall", "__builtin_nan", "__builtin_nanf",
        "rand", "random", "time", "abort", "exit", "_Exit", ERRNO_FUNCTION,
        "__atomic_clear", "__atomic_thread_fence", "__atomic_signal_fence", "__sync_synchronize",
        "__builtin_ia32_lfence", "__builtin_ia32_mfence", "__builtin_ia32_sfence", "__builtin_ia32_paddsw",
        "__builtin_ia32_psubsw", "__builtin_ia32_psubsw128", "__builtin_ia32_psubusw128", "__builtin_ia32_vec_ext_v2di",
        "__builtin_ia32_vec_ext_v4hi", "__builtin_ia32_vec_ext_v4sf", "__builtin_ia32_vec_ext_v4si",
        "__builtin_ia32_vec_ext_v8hi", "__builtin_ia32_vec_init_v4hi",
    }
)
CPROVER_NAME_PREFIX = "__CPROVER_"
STRING_CONVERSION = "s"
VALUE_CONVERSION = ""
CONVERSION_RE = re.compile(
    r"%[-+ #0']*(?P<width>\*|\d+)?(?:\.(?P<precision>\*|\d*))?"
    r"(?:(?:hh|h|ll|l|j|z|t|L)?(?P<value>[diouxXcaAeEfFgGp])|(?P<string>s)|(?P<percent>%))"
)


def own_models(called: Collection[str], defined: Collection[str]) -> frozenset[str]:
    needed = {model for caller, model in MODEL_CALLED_BY.items() if caller in called}
    return OWN_MODELS.intersection(called) | needed.difference(defined)


def refused_models(called: Collection[str]) -> frozenset[str]:
    unmeasured = CBMC_LIBRARY_MODELS.intersection(called) - OWN_MODELS - MEASURED_MODELS
    return BYTE_ARRAY_BUILT_INS.intersection(called) | {name for name in unmeasured if not name.startswith(CPROVER_NAME_PREFIX)}


def consumed_arguments(text: str) -> tuple[str, ...] | None:
    if "%" in CONVERSION_RE.sub("", text):
        return None
    consumed: list[str] = []
    for conversion in CONVERSION_RE.finditer(text):
        consumed += [VALUE_CONVERSION for star in (conversion["width"], conversion["precision"]) if star == "*"]
        if not conversion["percent"]:
            consumed.append(STRING_CONVERSION if conversion["string"] else VALUE_CONVERSION)
    return tuple(consumed)
