from __future__ import annotations

from dataclasses import dataclass

import pytest
from interface_support import SOURCE, InterfaceProject, messages, rules

from leanc.foundation.status import Outcome
from leanc.rules.c_symbols import LibraryReason

TARGET_TEMPLATE = """target:
  function: {name}
  signature: "{signature}"
  params:
    - {{name: x, type: "{param}", description: "input"}}
  returns:
    type: double
    description: "result"
"""
HEADER_TEMPLATE = "#ifndef NOCASE_H\n#define NOCASE_H\n{prototype};\n#endif\n"
POW_SIGNATURE = "double {name}(double x, double y)"
POW_BODY = "\n{\n    double r = 1.0;\n    for (int i = 0; i < (int)y && i < 12; i++) r *= x;\n    return r;\n}\n"
POW_HARNESS = """#include <assert.h>
#include <math.h>
#include "leanc.h"
#include "nocase.h"
int main(void)
{
    int n = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 10);
    double r = {name}(2.0, (double)n);
    LEANC_REACH("called");
    assert(r == exp2((double)n));
    return 0;
}
"""
POW_DRIVER = '#include "nocase.h"\nint main(void) { return {name}(2.0, 3.0) != 8.0; }\n'
STRTOD_SIGNATURE = "double {name}(const char *x, char **end)"
STRTOD_BODY = "\n{\n    double r = 0.0;\n    int i = 0;\n    while (i < 3 && x[i] >= '0' && x[i] <= '9') { r = r * 10.0 + (double)(x[i] - '0'); i++; }\n    if (end) *end = (char *)x + i;\n    return r;\n}\n"
STRTOD_HARNESS = """#define __OPTIMIZE__ 1
#undef __NO_INLINE__
#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "nocase.h"
int main(void)
{
    char s[2] = {nondet_char(), 0};
    LEANC_ASSUME(s[0] >= '0' && s[0] <= '9');
    double r = {name}(s, 0);
    LEANC_REACH("called");
    assert(r == atof(s));
    return 0;
}
"""
STRTOD_DRIVER = '#include "nocase.h"\nint main(void) { return {name}("3", 0) != 3.0; }\n'
RENAME_ADVICE = "rename the target in the spec, the protected header, the harness and the test driver"
APPROVE_ADVICE = "leanc spec approve"


@dataclass(frozen=True)
class TargetShape:
    signature: str
    param: str
    body: str
    harness: str
    driver: str

    def project(self, name: str) -> InterfaceProject:
        signature = self.signature.format(name=name)
        return InterfaceProject(
            header=HEADER_TEMPLATE.format(prototype=signature),
            sources={SOURCE: '#include "nocase.h"\n' + signature + self.body},
            harness=self.harness.replace("{name}", name),
            driver=self.driver.replace("{name}", name),
            target=TARGET_TEMPLATE.format(name=name, signature=signature, param=self.param),
        )


POW_ORACLE_EXP2 = TargetShape(POW_SIGNATURE, "double", POW_BODY, POW_HARNESS, POW_DRIVER)
STRTOD_ORACLE_INLINE_ATOF = TargetShape(STRTOD_SIGNATURE, "const char *", STRTOD_BODY, STRTOD_HARNESS, STRTOD_DRIVER)
SHAPES = {"pow-exp2-model": POW_ORACLE_EXP2, "strtod-atof-inline": STRTOD_ORACLE_INLINE_ATOF}


@pytest.mark.parametrize(("shape", "name"), [("pow-exp2-model", "pow"), ("strtod-atof-inline", "strtod")])
def test_target_named_after_a_library_function_fails_integrity(needs_clang, tmp_path, shape, name):
    result = SHAPES[shape].project(name).integrity(tmp_path)
    assert result.outcome is Outcome.FAIL and rules(result) == {"SYMBOL_OVERRIDE"}, result.summary
    found = messages(result, "SYMBOL_OVERRIDE")
    marker = f"defines the target '{name}', which is a library name ({LibraryReason.ISO_C.value})"
    assert len(found) == 1 and marker in found[0], found
    assert RENAME_ADVICE in found[0] and APPROVE_ADVICE in found[0] and "cannot fix it" in found[0], found


@pytest.mark.parametrize(("shape", "name"), [("pow-exp2-model", "mypow"), ("strtod-atof-inline", "mystrtod")])
def test_target_with_a_project_name_passes_integrity(needs_clang, tmp_path, shape, name):
    result = SHAPES[shape].project(name).integrity(tmp_path)
    assert result.outcome is Outcome.PASS, result.summary
