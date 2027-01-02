from __future__ import annotations

from collections.abc import Collection

from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, CHARACTER_FUNCTIONS, NUMBER_FUNCTIONS, QUOTIENT_FUNCTIONS
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS

__all__ = [
    "BYTE_ARRAY_BUILT_INS",
    "CHARACTER_TABLE",
    "ENDS_WITH_A_FAILURE",
    "ENDS_WITH_A_STATUS",
    "COPIED_BESIDE_AN_UNSEEN_TEXT",
    "EXACT_QUOTIENTS",
    "ERRNO_FUNCTION",
    "FLOATING_FUNCTIONS",
    "FORMAT_ARGUMENT",
    "HAVOC_SLICE",
    "HIDDEN_PLACE",
    "LOCALE_CHANGERS",
    "LOOPS_OVER_A_TEXT",
    "LOOP_OF_THE_ARRAY_CHECK",
    "LOOP_OF_THE_STORED_CHECK",
    "LOOP_OF_THE_TEXT_CHECK",
    "LOST_STORE",
    "MEASURED_MODELS",
    "MEMORY_READERS",
    "MEMORY_WRITERS",
    "MODELS_OF_THE_C_LOCALE",
    "MODEL_CALLED_BY",
    "MOVING_ALLOCATOR",
    "OWN_ALLOCATORS",
    "OVERLAPPING_TEXTS",
    "OWN_MODELS",
    "READERS_OF_PRINTED_TEXTS",
    "READERS_OF_THEIR_ARGUMENTS",
    "SAME_MODEL",
    "TEXT_ENDS",
    "TEXT_READERS",
    "TEXT_SCAN",
    "TEXT_WRITERS",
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
FORMAT_ARGUMENT = {"printf": 0, "fprintf": 1, "sprintf": 1, "snprintf": 2}
TEXT_WRITERS: frozenset[str] = frozenset({"sprintf", "snprintf"})
TEXT_READERS: frozenset[str] = frozenset({"puts", "fputs"}) | (NUMBER_FUNCTIONS - QUOTIENT_FUNCTIONS) | C23_STRING_TO_NUMBER_FUNCTIONS
TEXT_ENDS, HIDDEN_PLACE = "__VERIFIER_text_ends", "__VERIFIER_hidden_place"
EXACT_QUOTIENTS = ("__VERIFIER_quotientf", "__VERIFIER_quotient")
TEXT_SCAN, NUMBER_READER = "leanc_text_ends_in_array", "leanc_string_to_number"
READERS_OF_PRINTED_TEXTS: frozenset[str] = FORMAT_ARGUMENT.keys() | {"leanc_text_ends", "leanc_text_limit", "leanc_text_length"}
LOOP_OF_THE_TEXT_CHECK, LOOP_OF_THE_ARRAY_CHECK = f"{TEXT_SCAN}.0", "__VERIFIER_text_fits.0"
LOOP_OF_THE_STORED_CHECK = "__VERIFIER_chosen_text_fits.0"
LOOPS_OVER_A_TEXT = ("puts.0", "fputs.0", f"{NUMBER_READER}.0", "leanc_text_length.0")
SAME_MODEL = {"putc": "fputc", "putchar_unlocked": "putchar"}
MEMORY_WRITERS: frozenset[str] = frozenset({"memcpy", "memmove", "memset", "__builtin_memset", HAVOC_SLICE})
MEMORY_READERS: frozenset[str] = frozenset({"memcpy", "memmove", MOVING_ALLOCATOR})
ENDS_WITH_A_FAILURE: frozenset[str] = frozenset({"abort"})
ENDS_WITH_A_STATUS: frozenset[str] = frozenset({"exit", "_Exit"})
OWN_ALLOCATORS: frozenset[str] = frozenset({"malloc", "calloc"})
READERS_OF_THEIR_ARGUMENTS: frozenset[str] = frozenset(
    {
        "strlen", "strcmp", "strncmp", "strcasecmp", "strncasecmp", "memcmp", "strchr", "strrchr", "strcpy", "strncpy", "strcat", "strncat",
        "puts", "fputs", NUMBER_READER, TEXT_SCAN,
    }
)
OWN_MODELS: frozenset[str] = frozenset(
    {
        "strcmp", "strncmp", "strcasecmp", "strncasecmp", "memcmp", "strcpy", "strncpy", "strcat", "strncat", MOVING_ALLOCATOR, "putchar", "puts",
        "fputs", "fputc", "__atomic_test_and_set", TEXT_ENDS, *EXACT_QUOTIENTS, *FORMAT_ARGUMENT, *SAME_MODEL, *OWN_ALLOCATORS, *MEMORY_WRITERS,
        CHARACTER_TABLE, *CHARACTER_FUNCTIONS, *NUMBER_FUNCTIONS, *C23_STRING_TO_NUMBER_FUNCTIONS,
    }
)
OVERLAPPING_TEXTS: frozenset[str] = frozenset(f"{name} src/dst overlap" for name in ("strcpy", "strncpy", "strcat", "strncat"))
COPIED_BESIDE_AN_UNSEEN_TEXT = (
    "a text is copied inside one object, in a program that copies texts through pointers behind which Lean C cannot see every array"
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
        "strlen", "strchr", "strrchr",
        "abs", "labs", "llabs", "htonl", "htons", "ntohl", "ntohs",
        *FLOATING_FUNCTIONS, "__builtin_fabs", "__builtin_fabsf", "__builtin_fabsl",
        "__builtin_inff", "__builtin_infl", "__builtin_huge_val", "__builtin_huge_valf",
        "__builtin_huge_vall", "__builtin_nan", "__builtin_nanf",
        "rand", "random", "time", *ENDS_WITH_A_FAILURE, *ENDS_WITH_A_STATUS, ERRNO_FUNCTION,
        "__atomic_clear", "__atomic_thread_fence", "__atomic_signal_fence", "__sync_synchronize",
        "__builtin_ia32_lfence", "__builtin_ia32_mfence", "__builtin_ia32_sfence", "__builtin_ia32_paddsw",
        "__builtin_ia32_psubsw", "__builtin_ia32_psubsw128", "__builtin_ia32_psubusw128", "__builtin_ia32_vec_ext_v2di",
        "__builtin_ia32_vec_ext_v4hi", "__builtin_ia32_vec_ext_v4sf", "__builtin_ia32_vec_ext_v4si",
        "__builtin_ia32_vec_ext_v8hi", "__builtin_ia32_vec_init_v4hi",
    }
)
CPROVER_NAME_PREFIX = "__CPROVER_"


def own_models(called: Collection[str], defined: Collection[str]) -> frozenset[str]:
    needed = {model for caller, model in MODEL_CALLED_BY.items() if caller in called}
    return OWN_MODELS.intersection(called) | needed.difference(defined)


def refused_models(called: Collection[str]) -> frozenset[str]:
    unmeasured = CBMC_LIBRARY_MODELS.intersection(called) - OWN_MODELS - MEASURED_MODELS
    return BYTE_ARRAY_BUILT_INS.intersection(called) | {name for name in unmeasured if not name.startswith(CPROVER_NAME_PREFIX)}
