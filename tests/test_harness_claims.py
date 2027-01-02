from __future__ import annotations

import pytest
from native_replay_support import HEADER, SIMPLE, replay_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.properties import CLAIMS_DETAIL, count_claims
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import OPEN_ORDER, REPORTED_FAILURE

ITS_CLAIM = "assert(doubled == value + value);"
HELPER = "#include <assert.h>\nstatic inline void expect(int got, int want)\n{\n    assert(got == want);\n}\n"
CHECKS_ITSELF = '#include <assert.h>\n#include "p.h"\nint twice(int value)\n{\n    assert(value < 9);\n    return value * 2;\n}\n'
WRONG = '#include "p.h"\nint twice(int value)\n{\n    return value == 7 ? 13 : value * 2;\n}\n'
PRINTS = 'if (doubled != value * 2) printf("wrong for %d\\n", value);'
CLAIMS = {
    "an assertion": (ITS_CLAIM, 1),
    "a helper of a header": ("expect(doubled, value * 2);", 1),
    "an end with a failure": ("if (doubled != value * 2) abort();", 1),
    "an assertion of CBMC": ('__CPROVER_assert(doubled == value * 2, "twofold");', 1),
    "a printed text": (PRINTS, 0),
    "nothing": ("", 0),
}


def _harness(claim: str) -> str:
    return "#include <stdio.h>\n" + SIMPLE.replace(ITS_CLAIM, claim)


def _result(name: str, file: str | None, description: str = "assertion x") -> dict:
    return {"property": name, "description": description, "status": "SUCCESS", **({"sourceLocation": {"file": file, "line": "3"}} if file else {})}


@pytest.mark.usefixtures("needs_toolchain")
def test_the_report_says_whether_the_approved_files_claim_anything_about_a_result(tmp_path):
    for at, (claim, count) in enumerate(CLAIMS.values()):
        header = HEADER + HELPER if "expect" in claim else HEADER
        result = run_cbmc(replay_project(tmp_path / str(at), _harness(claim), WRONG if claim == PRINTS else CHECKS_ITSELF, header))
        assert result.outcome is Outcome.PASS and result.details[CLAIMS_DETAIL] == count, (claim, result.summary)
        [checked] = [text for text in result.details["assumptions"] if text.startswith("checked property classes")]
        assert ("a wrong result would not be reported" in checked) == (count == 0) != ("every assertion of the approved harness" in checked)


def test_only_an_assertion_of_an_approved_file_or_of_an_unknown_place_is_a_claim():
    editable = ["src/p.c", "./src/q.c"]
    claims = [_result("main.assertion.1", "harness/h.c"), _result("expect.assertion.1", "include/p.h"), _result("f.assertion.2", None)]
    claims.append(_result("main.assertion.7", "harness/h.c", REPORTED_FAILURE))
    others = [_result("twice.assertion.1", "src/p.c"), _result("other.assertion.1", "src/q.c"), _result("puts.assertion.1", "<builtin-library-puts>")]
    others += [_result("main.overflow.1", "harness/h.c", "arithmetic overflow on signed +"), _result("main.assertion.8", "harness/h.c", OPEN_ORDER)]
    assert count_claims(others, editable) == 0 and count_claims([*claims, *others], editable) == len(claims)
