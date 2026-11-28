from __future__ import annotations

import pytest
from integrity_support import EXAMPLES, READ_LINE, SOURCE, by_rule, integrity_gate, shipped

from leanc.foundation.status import Outcome
from leanc.rules.c_rules import c_source_violations, preprocessed_violations
from leanc.specs.loader import load_spec

DIVERGENCE_RULE = "TOOL_DIVERGENCE"
AFTER_EXPANSION = "after macro expansion"
BACKSLASH = chr(92)
ASTRAL = f"{BACKSLASH}U0001F680"
ASTRAL_UNITS = f'sizeof(u"{ASTRAL}") / sizeof(u"{ASTRAL}"[0])'
UTF8_BYTES = f"{BACKSLASH}xC3{BACKSLASH}xA9"
PREFIXED_TEXTS = [
    f"static const unsigned long N = {ASTRAL_UNITS};\n",
    f'static const char TAG[] = u8"{UTF8_BYTES}";\n',
    'static const int W[] = L"ab";\n',
    'static const unsigned int C = U"x"[0];\n',
    "static const unsigned long K = sizeof(u'a');\n",
    "static const int K = L'a';\n",
    '#define WIDE u"x"\n',
]
PLAIN_TEXTS = [
    f'static const char TAG[] = "{UTF8_BYTES}";\n',
    "static const int K = 'ab';\n",
    'static const char *s = "menu" "L";\n',
    "int menu = 1;\nint menuL = 2;\n",
    '/* u"x" L\'y\' */\n',
    '#define WIDE(s) u ## s\n',
]
PASTED_PREFIX_READ = f'#define WIDEN(s) u ## s\n    *out = arr[idx];\n    (void)sizeof(WIDEN("{ASTRAL}"));'


@pytest.mark.parametrize("text", PREFIXED_TEXTS)
def test_encoding_prefixed_literals_are_rejected(text):
    spec = load_spec(EXAMPLES / "safe_array_get" / "spec.yaml")
    assert [v.rule for v in c_source_violations(spec, SOURCE, text)] == [DIVERGENCE_RULE]


@pytest.mark.parametrize("text", PLAIN_TEXTS)
def test_unprefixed_literals_pass(text):
    spec = load_spec(EXAMPLES / "safe_array_get" / "spec.yaml")
    assert [v for v in c_source_violations(spec, SOURCE, text) if v.rule == DIVERGENCE_RULE] == []


def test_encoding_prefix_is_read_after_expansion():
    found = preprocessed_violations(SOURCE, f'# 1 "{SOURCE}"\nstatic const unsigned long N = {ASTRAL_UNITS};\n')
    [only] = found
    assert only.rule == DIVERGENCE_RULE and AFTER_EXPANSION in only.message


def test_pasted_encoding_prefix_fails_integrity(example_copy, needs_clang, tmp_path):
    result = integrity_gate(example_copy, tmp_path, shipped().replace(READ_LINE, PASTED_PREFIX_READ))
    assert result.outcome is Outcome.FAIL, result.summary
    assert any(AFTER_EXPANSION in d.message for d in by_rule(result, DIVERGENCE_RULE))
