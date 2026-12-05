from __future__ import annotations

__all__ = ["ISO_C_LIBRARY_NAMES", "ISO_C_LIBRARY_REVISION"]

ISO_C_LIBRARY_REVISION = "C17"

ISO_C_COMPLEX_NAMES: frozenset[str] = frozenset(
    {
        "cacos", "cacosf", "cacosl", "casin", "casinf", "casinl", "catan", "catanf", "catanl", "ccos", "ccosf", "ccosl",
        "csin", "csinf", "csinl", "ctan", "ctanf", "ctanl", "cacosh", "cacoshf", "cacoshl", "casinh", "casinhf",
        "casinhl", "catanh", "catanhf", "catanhl", "ccosh", "ccoshf", "ccoshl", "csinh", "csinhf", "csinhl", "ctanh",
        "ctanhf", "ctanhl", "cexp", "cexpf", "cexpl", "clog", "clogf", "clogl", "cabs", "cabsf", "cabsl", "cpow",
        "cpowf", "cpowl", "csqrt", "csqrtf", "csqrtl", "carg", "cargf", "cargl", "cimag", "cimagf", "cimagl", "conj",
        "conjf", "conjl", "cproj", "cprojf", "cprojl", "creal", "crealf", "creall",
    }
)
ISO_C_CTYPE_NAMES: frozenset[str] = frozenset(
    {
        "isalnum", "isalpha", "isblank", "iscntrl", "isdigit", "isgraph", "islower", "isprint", "ispunct", "isspace",
        "isupper", "isxdigit", "tolower", "toupper",
    }
)
ISO_C_FENV_NAMES: frozenset[str] = frozenset(
    {
        "feclearexcept", "fegetexceptflag", "feraiseexcept", "fesetexceptflag", "fetestexcept", "fegetround",
        "fesetround", "fegetenv", "feholdexcept", "fesetenv", "feupdateenv",
    }
)
ISO_C_INTTYPES_NAMES: frozenset[str] = frozenset(
    {
        "imaxabs", "imaxdiv", "strtoimax", "strtoumax", "wcstoimax", "wcstoumax",
    }
)
ISO_C_LOCALE_NAMES: frozenset[str] = frozenset(
    {
        "setlocale", "localeconv",
    }
)
ISO_C_MATH_NAMES: frozenset[str] = frozenset(
    {
        "acos", "acosf", "acosl", "asin", "asinf", "asinl", "atan", "atanf", "atanl", "atan2", "atan2f", "atan2l",
        "cos", "cosf", "cosl", "sin", "sinf", "sinl", "tan", "tanf", "tanl", "acosh", "acoshf", "acoshl", "asinh",
        "asinhf", "asinhl", "atanh", "atanhf", "atanhl", "cosh", "coshf", "coshl", "sinh", "sinhf", "sinhl", "tanh",
        "tanhf", "tanhl", "exp", "expf", "expl", "exp2", "exp2f", "exp2l", "expm1", "expm1f", "expm1l", "frexp",
        "frexpf", "frexpl", "ilogb", "ilogbf", "ilogbl", "ldexp", "ldexpf", "ldexpl", "log", "logf", "logl", "log10",
        "log10f", "log10l", "log1p", "log1pf", "log1pl", "log2", "log2f", "log2l", "logb", "logbf", "logbl", "modf",
        "modff", "modfl", "scalbn", "scalbnf", "scalbnl", "scalbln", "scalblnf", "scalblnl", "cbrt", "cbrtf", "cbrtl",
        "fabs", "fabsf", "fabsl", "hypot", "hypotf", "hypotl", "pow", "powf", "powl", "sqrt", "sqrtf", "sqrtl", "erf",
        "erff", "erfl", "erfc", "erfcf", "erfcl", "lgamma", "lgammaf", "lgammal", "tgamma", "tgammaf", "tgammal",
        "ceil", "ceilf", "ceill", "floor", "floorf", "floorl", "nearbyint", "nearbyintf", "nearbyintl", "rint", "rintf",
        "rintl", "lrint", "lrintf", "lrintl", "llrint", "llrintf", "llrintl", "round", "roundf", "roundl", "lround",
        "lroundf", "lroundl", "llround", "llroundf", "llroundl", "trunc", "truncf", "truncl", "fmod", "fmodf", "fmodl",
        "remainder", "remainderf", "remainderl", "remquo", "remquof", "remquol", "copysign", "copysignf", "copysignl",
        "nan", "nanf", "nanl", "nextafter", "nextafterf", "nextafterl", "nexttoward", "nexttowardf", "nexttowardl",
        "fdim", "fdimf", "fdiml", "fmax", "fmaxf", "fmaxl", "fmin", "fminf", "fminl", "fma", "fmaf", "fmal",
    }
)
ISO_C_SETJMP_NAMES: frozenset[str] = frozenset(
    {
        "setjmp", "longjmp",
    }
)
ISO_C_SIGNAL_NAMES: frozenset[str] = frozenset(
    {
        "signal", "raise",
    }
)
ISO_C_STDATOMIC_NAMES: frozenset[str] = frozenset(
    {
        "atomic_thread_fence", "atomic_signal_fence", "atomic_flag_test_and_set", "atomic_flag_test_and_set_explicit",
        "atomic_flag_clear", "atomic_flag_clear_explicit",
    }
)
ISO_C_STDIO_NAMES: frozenset[str] = frozenset(
    {
        "remove", "rename", "tmpfile", "tmpnam", "fclose", "fflush", "fopen", "freopen", "setbuf", "setvbuf", "fprintf",
        "fscanf", "printf", "scanf", "snprintf", "sprintf", "sscanf", "vfprintf", "vfscanf", "vprintf", "vscanf",
        "vsnprintf", "vsprintf", "vsscanf", "fgetc", "fgets", "fputc", "fputs", "getc", "getchar", "putc", "putchar",
        "puts", "ungetc", "fread", "fwrite", "fgetpos", "fseek", "fsetpos", "ftell", "rewind", "clearerr", "feof",
        "ferror", "perror",
    }
)
ISO_C_STDLIB_NAMES: frozenset[str] = frozenset(
    {
        "atof", "atoi", "atol", "atoll", "strtod", "strtof", "strtold", "strtol", "strtoll", "strtoul", "strtoull",
        "rand", "srand", "aligned_alloc", "calloc", "free", "malloc", "realloc", "abort", "atexit", "at_quick_exit",
        "exit", "_Exit", "getenv", "quick_exit", "system", "bsearch", "qsort", "abs", "labs", "llabs", "div", "ldiv",
        "lldiv", "mblen", "mbtowc", "wctomb", "mbstowcs", "wcstombs",
    }
)
ISO_C_STRING_NAMES: frozenset[str] = frozenset(
    {
        "memcpy", "memmove", "strcpy", "strncpy", "strcat", "strncat", "memcmp", "strcmp", "strcoll", "strncmp",
        "strxfrm", "memchr", "strchr", "strcspn", "strpbrk", "strrchr", "strspn", "strstr", "strtok", "memset",
        "strerror", "strlen",
    }
)
ISO_C_THREADS_NAMES: frozenset[str] = frozenset(
    {
        "call_once", "cnd_broadcast", "cnd_destroy", "cnd_init", "cnd_signal", "cnd_timedwait", "cnd_wait",
        "mtx_destroy", "mtx_init", "mtx_lock", "mtx_timedlock", "mtx_trylock", "mtx_unlock", "thrd_create",
        "thrd_current", "thrd_detach", "thrd_equal", "thrd_exit", "thrd_join", "thrd_sleep", "thrd_yield", "tss_create",
        "tss_delete", "tss_get", "tss_set",
    }
)
ISO_C_TIME_NAMES: frozenset[str] = frozenset(
    {
        "clock", "difftime", "mktime", "time", "timespec_get", "asctime", "ctime", "gmtime", "localtime", "strftime",
    }
)
ISO_C_UCHAR_NAMES: frozenset[str] = frozenset(
    {
        "mbrtoc16", "c16rtomb", "mbrtoc32", "c32rtomb",
    }
)
ISO_C_WCHAR_NAMES: frozenset[str] = frozenset(
    {
        "fwprintf", "fwscanf", "swprintf", "swscanf", "vfwprintf", "vfwscanf", "vswprintf", "vswscanf", "vwprintf",
        "vwscanf", "wprintf", "wscanf", "fgetwc", "fgetws", "fputwc", "fputws", "fwide", "getwc", "getwchar", "putwc",
        "putwchar", "ungetwc", "wcstod", "wcstof", "wcstold", "wcstol", "wcstoll", "wcstoul", "wcstoull", "wcscpy",
        "wcsncpy", "wmemcpy", "wmemmove", "wcscat", "wcsncat", "wcscmp", "wcscoll", "wcsncmp", "wcsxfrm", "wmemcmp",
        "wcschr", "wcscspn", "wcspbrk", "wcsrchr", "wcsspn", "wcsstr", "wcstok", "wmemchr", "wcslen", "wmemset",
        "wcsftime", "btowc", "wctob", "mbsinit", "mbrlen", "mbrtowc", "wcrtomb", "mbsrtowcs", "wcsrtombs",
    }
)
ISO_C_WCTYPE_NAMES: frozenset[str] = frozenset(
    {
        "iswalnum", "iswalpha", "iswblank", "iswcntrl", "iswdigit", "iswgraph", "iswlower", "iswprint", "iswpunct",
        "iswspace", "iswupper", "iswxdigit", "iswctype", "wctype", "towlower", "towupper", "towctrans", "wctrans",
    }
)
ISO_C_OBJECTS_NAMES: frozenset[str] = frozenset(
    {
        "errno", "stdin", "stdout", "stderr",
    }
)
ISO_C_LIBRARY_NAMES: frozenset[str] = frozenset().union(
    ISO_C_COMPLEX_NAMES,
    ISO_C_CTYPE_NAMES,
    ISO_C_FENV_NAMES,
    ISO_C_INTTYPES_NAMES,
    ISO_C_LOCALE_NAMES,
    ISO_C_MATH_NAMES,
    ISO_C_SETJMP_NAMES,
    ISO_C_SIGNAL_NAMES,
    ISO_C_STDATOMIC_NAMES,
    ISO_C_STDIO_NAMES,
    ISO_C_STDLIB_NAMES,
    ISO_C_STRING_NAMES,
    ISO_C_THREADS_NAMES,
    ISO_C_TIME_NAMES,
    ISO_C_UCHAR_NAMES,
    ISO_C_WCHAR_NAMES,
    ISO_C_WCTYPE_NAMES,
    ISO_C_OBJECTS_NAMES,
)
