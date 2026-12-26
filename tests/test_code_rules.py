from __future__ import annotations

import re
from pathlib import Path

import pytest
from cbmc_words_support import run_tool
from library_model_support import models_text, symbol_table

from leanc.llm.prompts import CODEGEN_SYSTEM, REPAIR_SYSTEM
from leanc.llm.prompts.rendering import CODE_RULES_HEADING, render_code_rules
from leanc.repair.code_rules import CBMC_ADVICE, INDUCTIVE_ADVICE, OPTIONAL_CHECK_ADVICE, RULES_ABOUT_AN_EDIT, code_rules
from leanc.repair.policy import CONTRACTS_ONLY_RULE, INDUCTIVE_CODE_EDIT_RULE, RULES, check_generated
from leanc.rules.acsl import ACSL_RULES
from leanc.rules.c_names import (
    CHARACTER_FUNCTIONS,
    LIBRARY_FUNCTIONS_WITH_CBMC_MODEL,
    LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL,
    TERMINATION_NAMES,
)
from leanc.rules.c_rules import RULES as INTEGRITY_RULES
from leanc.rules.lean_rules import LEAN_RULES
from leanc.rules.loop_contracts import LOOP_CONTRACT_RULES
from leanc.specs.loader import load_spec
from leanc.specs.model import CheckName, Spec
from leanc.toolchain.tools import find_cbmc

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
SOURCE = "src/safe_array.c"
GOOD = (EXAMPLES / "safe_array_get" / SOURCE).read_text(encoding="utf-8")
RULES_OF_THE_BUILT_OBJECT = {"UNBOUNDED_STACK", "STACK_FRAME_TOO_LARGE"}
REFUSED_BY_RULE = {
    "PATH_INVALID": {"../x.c": "int x;\n"},
    "PATH_NOT_EDITABLE": {"include/safe_array.h": "int x;\n"},
    "CPROVER_BUILTIN": "void f(void) { __CPROVER_assume(0); }\n",
    "ASSUMPTION_INJECTION": "void f(void) { __builtin_unreachable(); }\n",
    "ASSERT_REMOVED": "#define NDEBUG\n",
    "WARNING_SUPPRESSION": '#pragma clang diagnostic ignored "-Wall"\n',
    "SANITIZER_SUPPRESSION": '__attribute__((no_sanitize("address"))) void f(void) {}\n',
    "INCLUDE_ESCAPE": '#include "../other.h"\n',
    "DANGEROUS_CALL": 'void f(void) { system("x"); }\n',
    "INLINE_ASM": 'void f(void) { __asm__("nop"); }\n',
    "TRIVIALIZED_TARGET": {SOURCE: "int safe_array_get(void) { return 0; }\n"},
    "OBFUSCATION": "#define JOIN(a, b) a##b\n",
    "MISSING_TARGET": {SOURCE: "int other(void);\n"},
    "TOOL_DIVERGENCE": "#ifdef __clang__\n#endif\n",
    "PRAGMA": "#pragma pack(1)\n",
    "LINE_DIRECTIVE": '#line 5 "x.c"\n',
    "TRIGRAPH": "/* ??/ */\n",
    "SYMBOL_OVERRIDE": "int main(void) { return 0; }\n",
    "CONSTRUCTOR": "__attribute__((constructor)) void f(void) {}\n",
    "TERMINATION": "void f(void) { exit(0); }\n",
    "DANGEROUS_IMPORT": "void f(void) { fork(); }\n",
}
CHARACTER_CALLS = {name: f"{name}(b[0])" for name in CHARACTER_FUNCTIONS}
LIBRARY_CALLS = CHARACTER_CALLS | {
    "atoi": "atoi(s)", "atol": "atol(s)", "atoll": "atoll(s)", "strtol": "strtol(s, 0, 10)", "strtoll": "strtoll(s, 0, 10)",
    "strtoul": "strtoul(s, 0, 10)", "strtoull": "strtoull(s, 0, 10)", "div": "div(7, 2)", "ldiv": "ldiv(7, 2)", "lldiv": "lldiv(7, 2)",
    "abs": "abs(3)", "labs": "labs(3)", "llabs": "llabs(3)", "bzero": "bzero(b, 4)", "calloc": "calloc(1, 4)",
    "malloc": "malloc(4)", "realloc": "realloc(0, 8)", "free": "free(0)", "fprintf": 'fprintf(stderr, "x")',
    "printf": 'printf("x")', "fputs": 'fputs("x", stdout)', "puts": 'puts("x")', "putchar": "putchar('x')",
    "memcmp": "memcmp(b, s, 2)", "memcpy": "memcpy(b, s, 2)", "memmove": "memmove(b, s, 2)", "memset": "memset(b, 0, 2)",
    "strcat": "strcat(b, s)", "strchr": "strchr(s, 'a')", "strcmp": "strcmp(s, s)", "strcpy": "strcpy(b, s)",
    "strlen": "strlen(s)", "strncat": "strncat(b, s, 1)", "strncmp": "strncmp(s, s, 1)",
    "strncpy": "strncpy(b, s, 2)", "strrchr": "strrchr(s, 'a')", "fputc": "fputc('x', stdout)",
    "putc": "putc('x', stdout)", "memchr": "memchr(s, 'a', 2)", "strnlen": "strnlen(s, 3)", "strstr": "strstr(s, s)",
    "putchar_unlocked": "putchar_unlocked('x')", "snprintf": 'snprintf(b, 2, "x")', "sprintf": 'sprintf(b, "x")',
}
NO_BODY_RE = re.compile(r"no body for function (\w+)")


def _spec(example: str = "safe_array_get") -> Spec:
    return load_spec(EXAMPLES / example / "spec.yaml")


def _shown(spec: Spec, *, generation: bool) -> tuple[str, set[str]]:
    rules = code_rules(spec, generation=generation)
    return "\n".join(rules), {rule for rule in (text.partition(":")[0] for text in rules) if rule in RULES}


def test_the_rule_texts_are_the_checkers_own_and_complete():
    assert set(INTEGRITY_RULES) <= set(RULES)
    _, shown = _shown(_spec(), generation=True)
    assert shown == set(REFUSED_BY_RULE) | RULES_OF_THE_BUILT_OBJECT


@pytest.mark.parametrize("rule", REFUSED_BY_RULE)
def test_every_rule_shown_to_the_generator_refuses_an_answer(rule):
    refused = REFUSED_BY_RULE[rule]
    files = refused if isinstance(refused, dict) else {SOURCE: refused + GOOD}
    assert rule in {violation.rule for violation in check_generated(_spec(), files).violations}


def test_generation_is_not_told_about_edits_and_repair_is():
    _, generated = _shown(_spec(), generation=True)
    _, repaired = _shown(_spec(), generation=False)
    assert repaired - generated == RULES_ABOUT_AN_EDIT and generated < repaired


@pytest.mark.parametrize(
    "example,generation,expected",
    [
        ("wp_safe_array_get", True, set(ACSL_RULES)),
        ("wp_safe_array_get", False, set(ACSL_RULES)),
        ("lean_clamp", True, set()),
        ("lean_clamp", False, set(LEAN_RULES)),
        ("inductive_sponge", True, set()),
        ("inductive_sponge", False, {*LOOP_CONTRACT_RULES, INDUCTIVE_CODE_EDIT_RULE}),
        ("cpp_ring_buffer", False, None),
    ],
)
def test_the_rules_follow_the_sections_of_the_spec(example, generation, expected):
    text, shown = _shown(_spec(example), generation=generation)
    if expected is None:
        assert text == "" and render_code_rules(()) is None
        return
    _, plain = _shown(_spec(), generation=generation)
    assert shown - plain == expected and CONTRACTS_ONLY_RULE not in shown


@pytest.mark.parametrize("generation", [True, False])
def test_the_advice_about_moving_pointers_appears_only_with_the_inductive_gate(generation):
    assert INDUCTIVE_ADVICE in code_rules(_spec("inductive_sponge"), generation=generation)
    assert INDUCTIVE_ADVICE not in code_rules(_spec(), generation=generation)


def test_the_advice_for_an_optional_check_appears_only_when_the_spec_enables_it():
    spec = _spec()
    text, _ = _shown(spec, generation=True)
    assert set(spec.verification.checks) >= set(OPTIONAL_CHECK_ADVICE) and set(OPTIONAL_CHECK_ADVICE) <= set(CheckName.__args__)
    assert all(advice in text for advice in OPTIONAL_CHECK_ADVICE.values())
    no_checks = spec.model_copy(update={"verification": spec.verification.model_copy(update={"checks": []})})
    no_cbmc = spec.model_copy(update={"gates": [gate for gate in spec.gates if gate != "cbmc"]})
    for without in (no_checks, no_cbmc):
        assert not any(advice in _shown(without, generation=True)[0] for advice in OPTIONAL_CHECK_ADVICE.values())
    assert CBMC_ADVICE in text and CBMC_ADVICE not in _shown(no_cbmc, generation=True)[0]
    safety = [spec.contract.safety[0].model_copy(update={"checks": ["conversion"]})]
    in_contract = no_checks.model_copy(update={"contract": spec.contract.model_copy(update={"safety": safety})})
    assert OPTIONAL_CHECK_ADVICE["conversion"] in _shown(in_contract, generation=True)[0]


def test_every_library_name_in_the_prompt_is_in_its_table():
    text, _ = _shown(_spec(), generation=True)
    called = re.search(r"call only: ([\w, ]+);", text).group(1).split(", ")
    without_body = re.search(r"no body for ([\w, ]+):", text).group(1).split(", ")
    assert set(called) == LIBRARY_FUNCTIONS_WITH_CBMC_MODEL and set(without_body) == LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL
    ended = re.search(r"non-local control flow \(([\w, .]+)\)", text).group(1).split(", ")
    assert set(ended) - {"...", "__builtin_trap"} <= TERMINATION_NAMES
    assert "the functions the request allows" in CODEGEN_SYSTEM and "library functions the request allows" in REPAIR_SYSTEM


def test_cbmc_gets_a_body_for_exactly_the_functions_the_prompt_offers(needs_cbmc, tmp_path):
    assert set(LIBRARY_CALLS) == LIBRARY_FUNCTIONS_WITH_CBMC_MODEL | LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL
    calls = "".join(f"    {call};\n" for call in LIBRARY_CALLS.values())
    headers = "".join(f"#include <{name}.h>\n" for name in ("ctype", "stdio", "stdlib", "string", "strings"))
    program = f'{headers}int main(void)\n{{\n    char b[16] = "z";\n    const char *s = "ab";\n{calls}    return 0;\n}}\n'
    (tmp_path / "calls.c").write_text(program, encoding="utf-8")
    (tmp_path / "models.i").write_text(models_text(symbol_table(tmp_path, "calls.c", "-D_GNU_SOURCE")), encoding="utf-8")
    shown = run_tool([find_cbmc(), "calls.c", "models.i", "-D_GNU_SOURCE", "--unwind", "20", "--show-vcc"], tmp_path)
    assert set(NO_BODY_RE.findall(shown.stdout + shown.stderr)) == LIBRARY_FUNCTIONS_WITHOUT_CBMC_MODEL


def test_the_rules_are_rendered_as_one_list():
    rendered = render_code_rules(("first", "second"))
    assert rendered == f"{CODE_RULES_HEADING}\n- first\n- second"
