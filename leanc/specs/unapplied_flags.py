from __future__ import annotations

import re
from collections.abc import Iterable
from enum import Enum

OPTIMISATION_LEVELS = ("-O[0123sgz]?",)
UNOPTIMISED = "-O0"
UNDEFINED_BEHAVIOUR_CHOICES = (
    "-f(no-)?(wrapv|strict-overflow|strict-aliasing|delete-null-pointer-checks)",
    "-ftrapv",
    "-ftrivial-auto-var-init=(zero|pattern|uninitialized)",
)
DEFAULT_OR_STRICTER_SEMANTICS = (
    "-ffp-contract=(on|off)",
    "-ffp-model=(precise|strict)",
    "-f(no-)?rounding-math",
    "-fno-(fast-math|finite-math-only|unsafe-math-optimizations|associative-math|reciprocal-math)",
    "-f(signed-zeros|trapping-math|math-errno)",
    "-fno-(short-enums|short-wchar|pack-struct|common)",
    "-m64",
    "-mfpmath=sse",
)
CODE_GENERATION = (
    "-f(no-)?(pic|PIC|pie|PIE|plt|semantic-interposition)",
    "-f(no-)?omit-frame-pointer",
    "-m(no-)?(omit-leaf-frame-pointer|red-zone)",
    "-mstackrealign",
    "-f(no-)?stack-protector",
    "-fstack-protector-(strong|all)",
    "-f(no-)?stack-clash-protection",
    "-fcf-protection(=(full|branch|return|none))?",
    "-fzero-call-used-regs=(skip|(used|all)(-gpr)?(-arg)?)",
    "-f(no-)?(function|data)-sections",
    "-f(no-)?(asynchronous-)?unwind-tables",
    "-f(no-)?exceptions",
    "-fvisibility=(default|hidden|internal|protected)",
    "-f(no-)?(inline|inline-functions|unroll-loops|optimize-sibling-calls|jump-tables)",
    "-finline-hint-functions",
    "-f(no-)?((tree-)?(slp-)?vectorize)",
    "-f(no-)?align-(functions|loops)",
    "-falign-(functions|loops)=[0-9]+",
    "-f(no-)?builtin",
    "-fno-builtin-[A-Za-z_][A-Za-z0-9_]*",
    "-f(no-)?ident",
    "-f(no-)?lto(=(full|thin|auto|jobserver))?",
    "-f(no-)?fat-lto-objects",
    "-fembed-bitcode(=(all|bitcode|marker|off))?",
    "-mtune=[A-Za-z0-9_.-]+",
    "-mcmodel=(small|medium|large|kernel)",
    "-mprefer-vector-width=(none|128|256|512)",
    "-ftls-model=(global-dynamic|local-dynamic|initial-exec|local-exec)",
    "-mstack-alignment=[0-9]+",
    "-m(no-)?vzeroupper",
    "-fno-merge-all-constants",
)
TOOL_OUTPUT = (
    "-pipe",
    "-v",
    "-fstack-usage",
    "-(f|no-|fno-)?integrated-as",
    "-f(no-)?record-(gcc-switches|command-line)",
    "-Q[ny]",
    "--?save-temps(=(cwd|obj))?",
    "-f(no-)?(debug-types-section|standalone-debug|limit-debug-info|debug-macro)",
    "-f(no-)?(color|caret)-diagnostics",
    "-f(no-)?diagnostics-[a-z-]+(=[A-Za-z0-9_-]+)?",
    "-f(error-limit|max-errors|tabstop|message-length)=[0-9]+",
    "-Qunused-arguments",
    "-W(no-)?deprecated",
)
LINKING = (
    "-l[A-Za-z0-9_+.-]+",
    "-fuse-ld=(bfd|gold|lld|mold)",
    "-s",
    "-static",
    "-shared",
    "-pie",
    "-no-pie",
    "-rdynamic",
    "-pthread",
)
INSTRUCTION_SET_NAMES = (
    "adx|aes|avx(2|vnni|ifma|512[a-z0-9]+)?|bmi2?|clflushopt|clwb|crc32|cx16|f16c|fma4?|fsgsbase|gfni|lzcnt|movbe|pclmul|"
    "popcnt|prfchw|rdrnd|rdseed|sahf|sha|sse(2|3|4|4\\.1|4\\.2|4a)?|ssse3|tbm|vaes|vpclmulqdq|xop|xsave(c|opt|s)?"
)
INSTRUCTION_SETS = (
    "-march=[A-Za-z0-9_.-]+",
    f"-m({INSTRUCTION_SET_NAMES})",
    "-mno-(avx(2|512[a-z0-9]+)?|bmi2?|f16c|fma4?|lzcnt|popcnt)",
)
FRONT_END_SEMANTICS = (
    "-ffreestanding",
    "-fshort-enums",
    "-fpack-struct(=[0-9]+)?",
    "-m(no-)?(align-double|ms-bitfields)",
    "-mlong-double-(64|80|128)",
    "-f(no-)?(ms-extensions|blocks|gnu89-inline)",
    "-f(un)?signed-bitfields",
    "-fno-(math-errno|trapping-math)",
    "-fexcess-precision=(standard|fast|16)",
    "-ffp-eval-method=(source|double|extended)",
    "-fstrict-flex-arrays(=[0123])?",
    "-fmacro-prefix-map=.+",
)
INCLUDE_SEARCH_AND_UNDEFINITION = ("-(isystem|iquote|idirafter).+", "-U.+", "--undefine-macro=.+")


class FlagEffect(Enum):
    MACROS_ONLY = "macros only"
    FRONT_END_OUTPUT = "front-end output"
    UNKNOWN = "unknown"


def _any_of(*families: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{spelling})" for family in families for spelling in family))


_OPTIMISATION_LEVEL_RE = _any_of(OPTIMISATION_LEVELS)
_MACROS_ONLY_RE = _any_of(
    OPTIMISATION_LEVELS,
    UNDEFINED_BEHAVIOUR_CHOICES,
    DEFAULT_OR_STRICTER_SEMANTICS,
    CODE_GENERATION,
    TOOL_OUTPUT,
    LINKING,
)
_TOOL_OUTPUT_RE = _any_of(TOOL_OUTPUT)
_FRONT_END_OUTPUT_RE = _any_of(INSTRUCTION_SETS, FRONT_END_SEMANTICS, INCLUDE_SEARCH_AND_UNDEFINITION)


def flag_effect(flag: str) -> FlagEffect:
    if _MACROS_ONLY_RE.fullmatch(flag):
        return FlagEffect.MACROS_ONLY
    if _FRONT_END_OUTPUT_RE.fullmatch(flag):
        return FlagEffect.FRONT_END_OUTPUT
    return FlagEffect.UNKNOWN


def without_tool_output(flags: Iterable[str]) -> list[str]:
    return [flag for flag in flags if _TOOL_OUTPUT_RE.fullmatch(flag) is None]


def flags_with_effect(flags: Iterable[str], effect: FlagEffect) -> tuple[str, ...]:
    return tuple(flag for flag in flags if flag_effect(flag) is effect)


def may_optimise(flags: Iterable[str]) -> bool:
    return any(_OPTIMISATION_LEVEL_RE.fullmatch(flag) and flag != UNOPTIMISED for flag in flags)
