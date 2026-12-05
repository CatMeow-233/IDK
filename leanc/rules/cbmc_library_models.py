from __future__ import annotations

import re

__all__ = [
    "CBMC_LIBRARY_MODELS",
    "CBMC_LIBRARY_MODELS_VERSION",
    "CBMC_MODEL_INTERNAL_HELPERS",
    "library_model_names",
]

CBMC_LIBRARY_MODELS_VERSION = "5.95.1"
CBMC_LIBRARY_MODEL_MARKER = re.compile(rb'#line 1 "<builtin-library-([^>"]*)>"')
C_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MODEL_NAME_ENCODING = "ascii"

CBMC_MODEL_INTERNAL_HELPERS: frozenset[str] = frozenset({"pthread_mutex_cleanup", "pthread_rwlock_cleanup"})

CBMC_LIBRARY_MODELS: frozenset[str] = frozenset(
    {
        "CreateThread", "ExitThread", "QueryPerformanceFrequency", "_Exit", "_InterlockedAdd",
        "_InterlockedAddLargeStatistic", "_InterlockedAnd", "_InterlockedAnd16", "_InterlockedAnd8",
        "_InterlockedCompareExchange", "_InterlockedCompareExchange16", "_InterlockedCompareExchange64",
        "_InterlockedCompareExchange8", "_InterlockedDecrement", "_InterlockedDecrement16", "_InterlockedExchange",
        "_InterlockedExchange16", "_InterlockedExchange8", "_InterlockedExchangeAdd", "_InterlockedExchangeAdd16",
        "_InterlockedExchangeAdd8", "_InterlockedIncrement16", "_InterlockedOr", "_InterlockedOr16",
        "_InterlockedOr8", "_InterlockedXor", "_InterlockedXor16", "_InterlockedXor8", "_ReadBarrier",
        "_ReadWriteBarrier", "_WriteBarrier", "__CPROVER_contracts_library", "__CPROVER_danger_execute",
        "__CPROVER_deallocate", "__CPROVER_isgreaterd", "__CPROVER_isgreaterequald", "__CPROVER_isgreaterequalf",
        "__CPROVER_isgreaterf", "__CPROVER_islessd", "__CPROVER_islessequald", "__CPROVER_islessequalf",
        "__CPROVER_islessf", "__CPROVER_islessgreaterd", "__CPROVER_islessgreaterf", "__CPROVER_isunorderedd",
        "__CPROVER_isunorderedf", "__InterlockedIncrement", "___errno", "__acrt_iob_func", "__asm_fldcw",
        "__asm_fnstcw", "__asm_fstcw", "__asm_lfence", "__asm_mfence", "__asm_sfence", "__atomic_always_lock_free",
        "__atomic_clear", "__atomic_is_lock_free", "__atomic_signal_fence", "__atomic_test_and_set",
        "__atomic_thread_fence", "__builtin___memcpy_chk", "__builtin___memmove_chk", "__builtin___memset_chk",
        "__builtin___strcat_chk", "__builtin___strcpy_chk", "__builtin___strncat_chk", "__builtin___strncpy_chk",
        "__builtin_abs", "__builtin_alloca", "__builtin_fabs", "__builtin_fabsf", "__builtin_fabsl",
        "__builtin_flt_rounds", "__builtin_huge_val", "__builtin_huge_valf", "__builtin_huge_vall",
        "__builtin_ia32_lfence", "__builtin_ia32_mfence", "__builtin_ia32_paddsw", "__builtin_ia32_psubsw",
        "__builtin_ia32_psubsw128", "__builtin_ia32_psubusw128", "__builtin_ia32_sfence",
        "__builtin_ia32_vec_ext_v16qi", "__builtin_ia32_vec_ext_v2di", "__builtin_ia32_vec_ext_v4hi",
        "__builtin_ia32_vec_ext_v4sf", "__builtin_ia32_vec_ext_v4si", "__builtin_ia32_vec_ext_v8hi",
        "__builtin_ia32_vec_init_v4hi", "__builtin_inf", "__builtin_inff", "__builtin_infl", "__builtin_isinf",
        "__builtin_isinff", "__builtin_isnan", "__builtin_isnanf", "__builtin_labs", "__builtin_llabs",
        "__builtin_memset", "__builtin_nan", "__builtin_nanf", "__delete", "__delete_array", "__errno",
        "__errno_location", "__error", "__fgets_chk", "__finite", "__finitef", "__finitel", "__flt_rounds",
        "__fpclassify", "__fpclassifyd", "__fpclassifyf", "__fpclassifyl", "__fprintf_chk", "__fread_chk", "__isinf",
        "__isinff", "__isinfl", "__isnan", "__isnanf", "__isnanl", "__isnormalf", "__isoc99_fscanf", "__isoc99_scanf",
        "__isoc99_sscanf", "__isoc99_vfscanf", "__isoc99_vscanf", "__isoc99_vsscanf", "__new", "__new_array",
        "__placement_new", "__printf_chk", "__signbit", "__signbitd", "__signbitf", "__sigsetjmp",
        "__sort_of_CPROVER_remainder", "__sort_of_CPROVER_remainderf", "__sort_of_CPROVER_remainderl",
        "__sort_of_CPROVER_round_to_integral", "__sort_of_CPROVER_round_to_integralf",
        "__sort_of_CPROVER_round_to_integrall", "__spawned_thread", "__stdio_common_vfprintf",
        "__stdio_common_vfscanf", "__stdio_common_vsscanf", "__sync_synchronize", "__syslog_chk", "__vfprintf_chk",
        "_beginthread", "_beginthreadex", "_close", "_controlfp", "_dclass", "_dsign", "_errno", "_fdclass",
        "_fdopen", "_fdsign", "_fopen", "_getopt", "_isnan", "_ldclass", "_ldsign", "_longjmp", "_mm_adds_epi16",
        "_mm_adds_epu16", "_mm_extract_epi16", "_mm_extract_epi32", "_mm_extract_pi16", "_mm_lfence", "_mm_mfence",
        "_mm_set_epi16", "_mm_set_epi32", "_mm_set_pi16", "_mm_setr_epi16", "_mm_setr_epi32", "_mm_setr_pi16",
        "_mm_subs_epi16", "_mm_subs_epu16", "_mmap", "_munmap", "_pipe", "_pthread_join", "_read", "_setjmp",
        "_sleep", "_status87", "_statusfp", "_statusfp2", "_strftime", "_time32", "_time64", "_usleep", "_write",
        "abort", "abs", "alloca", "asctime", "atoi", "atol", "bzero", "call_once", "calloc", "ceil", "ceilf", "ceill",
        "close", "closelog", "cnd_broadcast", "cnd_destroy", "cnd_init", "cnd_signal", "cnd_timedwait", "cnd_wait",
        "copysign", "copysignf", "copysignl", "cos", "cosf", "cosl", "ctime", "err", "errx", "exit", "exp", "exp2",
        "exp2f", "exp2l", "expf", "expl", "fabs", "fabsf", "fabsl", "fclose", "fclose_cleanup", "fcntl", "fdim",
        "fdimf", "fdiml", "fdopen", "fegetround", "feof", "ferror", "fesetround", "fflush", "fgetc", "fgets",
        "fileno", "floor", "floorf", "floorl", "fmax", "fmaxf", "fmaxl", "fmin", "fminf", "fminl", "fmod", "fmodf",
        "fmodl", "fopen", "fprintf", "fpurge", "fputs", "fread", "free", "freopen", "fscanf", "fseek", "ftell",
        "fwrite", "getc", "getchar", "getenv", "gethostbyaddr", "gethostbyname", "gethostent", "getopt",
        "getopt_long", "getpwnam", "getpwuid", "getrandom", "getw", "gmtime", "gmtime_r", "htonl", "htons", "imaxabs",
        "inet_addr", "inet_aton", "inet_network", "inet_ntoa", "isalnum", "isalpha", "isblank", "iscntrl", "isdigit",
        "isfinite", "isgraph", "isinf", "isinff", "isinfl", "islower", "isnan", "isnanf", "isnanl", "isnormal",
        "isprint", "ispunct", "isspace", "isupper", "isxdigit", "kill", "labs", "llabs", "llrint", "llrintf",
        "llrintl", "llround", "llroundf", "llroundl", "localeconv", "localtime", "localtime_r", "log", "logf", "logl",
        "longjmp", "lrint", "lrintf", "lrintl", "lround", "lroundf", "lroundl", "malloc", "memcmp", "memcpy",
        "memmove", "memset", "mktime", "mmap", "modf", "modff", "modfl", "mtx_destroy", "mtx_init", "mtx_lock",
        "mtx_timedlock", "mtx_trylock", "mtx_unlock", "munmap", "nan", "nanf", "nanl", "nearbyint", "nearbyintf",
        "nearbyintl", "nextUp", "nextUpf", "nextUpl", "ntohl", "ntohs", "openlog", "perror", "pipe", "posix_memalign",
        "pow", "powf", "powl", "printf", "pthread_barrier_destroy", "pthread_barrier_init", "pthread_barrier_wait",
        "pthread_cancel", "pthread_cond_broadcast", "pthread_cond_init", "pthread_cond_signal", "pthread_cond_wait",
        "pthread_create", "pthread_exit", "pthread_getspecific", "pthread_join", "pthread_key_create",
        "pthread_key_delete", "pthread_mutex_destroy", "pthread_mutex_init", "pthread_mutex_lock",
        "pthread_mutex_trylock", "pthread_mutex_unlock", "pthread_mutexattr_settype", "pthread_rwlock_destroy",
        "pthread_rwlock_init", "pthread_rwlock_rdlock", "pthread_rwlock_tryrdlock", "pthread_rwlock_trywrlock",
        "pthread_rwlock_unlock", "pthread_rwlock_wrlock", "pthread_setspecific", "pthread_spin_lock",
        "pthread_spin_trylock", "pthread_spin_unlock", "putchar", "puts", "rand", "rand_r", "random", "read",
        "realloc", "remainder", "remainderf", "remainderl", "rewind", "rint", "rintf", "rintl", "round", "roundf",
        "roundl", "scanf", "sem_destroy", "sem_getvalue", "sem_init", "sem_post", "sem_post_multiple",
        "sem_timedwait", "sem_trywait", "sem_wait", "setjmp", "setlocale", "siglongjmp", "signbit", "sigsetjmp",
        "sin", "sinf", "sinl", "sleep", "sqrt", "sqrtf", "sqrtl", "sscanf", "strcasecmp", "strcat", "strchr",
        "strcmp", "strcpy", "strdup", "strerror", "strftime", "strlen", "strncasecmp", "strncat", "strncmp",
        "strncpy", "strrchr", "strtol", "sysconf", "syslog", "thrd_create", "thrd_current", "thrd_equal", "thrd_exit",
        "thrd_sleep", "thrd_yield", "time", "timegm", "tolower", "toupper", "trunc", "truncf", "truncl", "unlink",
        "usleep", "valloc", "vasprintf", "vfprintf", "vfscanf", "vscanf", "vsscanf", "warn", "warnx", "write",
    }
)


def library_model_names(binary: bytes) -> frozenset[str]:
    found = (match.decode(MODEL_NAME_ENCODING, "replace") for match in CBMC_LIBRARY_MODEL_MARKER.findall(binary))
    return frozenset(name for name in found if C_IDENTIFIER_RE.fullmatch(name))
