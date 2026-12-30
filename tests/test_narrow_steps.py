from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.toolchain.tools import find_cbmc, find_clang

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

DECLARATIONS = """typedef signed char byte;
enum __attribute__((packed)) tiny { TINY_BELOW = -1, TINY_ABOVE = 127 }; enum __attribute__((packed)) little { LITTLE_BELOW = -1, LITTLE_ABOVE = 32767 };
enum __attribute__((packed)) flat { FLAT, FLAT_ABOVE = 255 }; enum side { SIDE_BELOW = -1, SIDE_ABOVE = 0x7fffffff }; enum mode { MODE, MODE_ABOVE = 0x7fffffff };
struct fields {
    signed char c5 : 5, c8 : 8; short s5 : 5, s16 : 16; int i5 : 5, i8 : 8, i31 : 31; long l5 : 5, l33 : 33;
    unsigned char u8 : 8; unsigned n3 : 3; enum side side : 4; enum mode mode : 3; enum tiny tiny : 5, whole : 8;
};
"""
TYPES = {
    "signed char": (-128, 127), "char": (-128, 127), "byte": (-128, 127), "volatile short": (-32768, 32767), "_Atomic short": (-32768, 32767),
    "enum tiny": (-128, 127), "enum little": (-32768, 32767), "enum flat": (0, 255), "unsigned char": (0, 255), "unsigned short": (0, 65535),
}
FIELDS = {
    "c5": (-16, 15), "c8": (-128, 127), "s5": (-16, 15), "s16": (-32768, 32767), "i5": (-16, 15), "i8": (-128, 127), "i31": (-(2**30), 2**30 - 1),
    "l5": (-16, 15), "l33": (-(2**32), 2**32 - 1), "u8": (0, 255), "n3": (0, 7), "side": (-8, 7), "mode": (0, 7), "tiny": (-16, 15), "whole": (-128, 127),
}
ENUM_FIELDS_OF_SOME_BITS = ("side", "mode", "tiny")
STEPS = {"@++": 1, "@--": -1, "++@": 1, "--@": -1}
PLACES = {
    "a variable": "{t} m = ({t}){v};", "an element": "{t} all[3] = {{0}}; all[1] = ({t}){v};",
    "behind a pointer": "struct {{ {t} at; }} box, *p = &box; p->at = ({t}){v};",
}
NAMES = {"a variable": "m", "an element": "all[one]", "behind a pointer": "p->at"}
SIGNED_REPORT_RE = re.compile(r"^\[(?:step_(\d+)|main)\.overflow\.\d+\] line \d+ arithmetic overflow on (.*) in .*: FAILURE$", re.MULTILINE)
CONTEXTS = {
    "for (signed char i = 120; i > 0; i++) rounds++;": 8, "signed char i = 127; if (i++ > 0) rounds = i;": -128, "char s[2] = {127}; char *p = s; ++*p++; rounds = s[0];": -128,
    "short i = -32768; rounds = i-- + 1; rounds += i;": 0, "signed char i = 127; (void)i++; rounds = (i++, i);": -127, "signed char i = 127; rounds = ({ i++; });": 127,
    "signed char i = -128; do rounds++; while (--i > 0 && rounds < 5);": 5, "signed char i = 127; rounds = i++ ? i-- : 0; rounds += i;": -1,
    "signed char t[2] = {127, 5}; int k = 0; t[k++]++; rounds = t[0] + k;": -127,
}
ENUM_BIT_FIELD = "enum stage { NEW, OPEN, DONE }; struct job { enum stage stage : 3; unsigned tries : 5; } job = {NEW, 0};"
UNREAD_STEPS = {
    "if (rounds == 0) job.stage++;": 1, "if (rounds) rounds = 0; else job.stage++;": 1, "if (!rounds) job.stage++; else job.stage--;": 1,
    "while (rounds++ < 2) job.stage++;": 2, "do job.stage++; while (++rounds < 2);": 2, "for (; rounds < 2; rounds++) job.stage++;": 2,
    "for (job.stage++; rounds < 2; rounds++, job.stage++);": 3, "for (; rounds < 2; job.stage++, rounds++);": 2, "for (; rounds < 2; (job.stage++), rounds++);": 2,
    "switch (rounds) case 0: job.stage++;": 1, "switch (rounds) { case 1: job.stage--; break; default: job.stage++; }": 1, "goto on; on: job.stage++;": 1,
    "(void)job.stage++;": 1, "(void)(job.stage++);": 1, "job.stage++, rounds++;": 1, "rounds = (job.stage++, 5);": 1, "(job.stage++);": 1,
    "({ if (rounds == 0) job.stage++; });": 1, "if (rounds == 0) if (rounds) ; else job.stage++;": 1,
    "rounds ? job.stage-- : job.stage++;": 1, "(void)(rounds ? job.stage-- : (job.stage++));": 1, "rounds == 0 ? job.stage++ : rounds++;": 1,
    "for (; rounds < 2; rounds ? job.stage-- : job.stage++, rounds++);": 0, "rounds ? 0 : rounds == 0 ? job.stage++ : 5;": 1,
    "rounds == 0 && job.stage++;": 1, "rounds || job.stage++;": 1, "rounds == 0 && (rounds || job.stage++);": 1, "(int)job.stage++;": 1,
}
READ_STEPS = [
    "rounds = ({ job.stage++; });", "rounds = ({ on: job.stage++; });", "rounds = (rounds++, job.stage++);", "if (job.stage++) rounds++;",
    "rounds = rounds ? 1 : job.stage++;", "if (rounds || job.stage++) rounds++;", "rounds = (int)job.stage++;", "job.stage++ ? rounds++ : rounds--;",
    "job.stage++ && rounds++;", "({ rounds ? 1 : job.stage++; }) ? rounds++ : 0;",
]


def _step(index: int, place: str, declared: str, step: str, before: int, limits: tuple[int, int], *, is_read: bool) -> str:
    low, high = limits
    after = before + STEPS[step]
    after = low if after > high else high if after < low else after
    result = before if step.startswith("@") else after
    used = f"long result = {step.replace('@', place)};" if is_read else f"{step.replace('@', place)}; long result = {result};"
    claim = f'__CPROVER_assert(result == {result} && {place} == {after}, "step {index}");'
    return f"static void step_{index}(void) {{ int one = 1; (void)one; {declared} {used} {claim} }}\n"


def _steps() -> list[str]:
    written = []
    for name, limits in TYPES.items():
        for where, declared in PLACES.items():
            for step in STEPS:
                for before in limits:
                    written.append((NAMES[where], declared.format(t=name, v=before), step, before, limits, True))
    for name, limits in FIELDS.items():
        for step in STEPS:
            for before in (*limits, limits[1] - 1):
                is_read = not step.startswith("@") or name not in ENUM_FIELDS_OF_SOME_BITS
                written.append((f"s.{name}", f"struct fields s; s.{name} = {before};", step, before, limits, is_read))
    return [_step(index, *case[:-1], is_read=case[-1]) for index, case in enumerate(written)]


def _failures(directory: Path, text: str, *flags: str) -> tuple[list[str], set[str]]:
    (directory / "steps.i").write_text(text, encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "steps.i", "--unwind", "12", "--unwinding-assertions", "--signed-overflow-check", *flags])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return re.findall(r"^\[.*\] line \d+ (.*): FAILURE$", done.stdout, re.MULTILINE), {kind for _, kind in SIGNED_REPORT_RE.findall(done.stdout)}


def _program(steps: list[str]) -> str:
    calls = " ".join(f"step_{index}();" for index in range(len(steps)))
    return f'# 1 "{SOURCE}"\n{DECLARATIONS}{"".join(steps)}int main(void) {{ {calls} return 0; }}\n'


def _native(directory: Path, text: str) -> str:
    text = f"#include <stdio.h>\n#define __CPROVER_assert(holds, text) if (!(holds)) puts(text)\n{text.partition(chr(10))[2]}"
    (directory / "native.c").write_text(text, encoding="utf-8")
    options = ["-std=gnu17", "-w", "-fsanitize=undefined", "-fno-sanitize-recover=all"]
    built = run_in(directory, [str(find_clang()), *options, "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr[-800:]
    ran = run_in(directory, [str(directory / "native")])
    return ran.stdout + ran.stderr


def test_a_step_of_a_narrow_number_gives_the_value_of_the_build_and_no_report(tmp_path):
    text = _program(_steps())
    assert _native(tmp_path, text) == ""
    read = checked_text(tmp_path / "project", text, ())
    assert _failures(tmp_path, whole_program(read)) == ([], set())


def test_the_check_of_conversions_still_reports_a_step_beyond_the_type(tmp_path):
    steps = [
        _step(index, "m", f"{name} m = ({name}){before};", step, before, limits, is_read=True)
        for index, (name, limits, step, before) in enumerate(
            (name, limits, step, limits[STEPS[step] > 0]) for name, limits in TYPES.items() if name != "_Atomic short" for step in STEPS
        )
    ]
    read = checked_text(tmp_path / "project", _program(steps), ("conversion",))
    (tmp_path / "steps.i").write_text(whole_program(read), encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "steps.i", "--signed-overflow-check", "--conversion-check"])
    reported = {int(step) for step in re.findall(r"^\[step_(\d+)\.(?:overflow|assertion)\.\d+\] line \d+ arithmetic overflow .*: FAILURE$", done.stdout, re.MULTILINE)}
    assert reported == set(range(len(steps))) and ": FAILURE" in done.stdout


def test_cbmc_reports_a_step_of_a_signed_narrow_number_in_the_text_as_written(tmp_path):
    steps = [_step(0, "m", "signed char m = 127;", "@++", 127, (-128, 127), is_read=True), _step(1, "s.c8", "struct fields s; s.c8 = -128;", "--@", -128, (-128, 127), is_read=True)]
    assert _failures(tmp_path, _program(steps))[1] == {"signed +", "signed -"}


@pytest.mark.parametrize("code", CONTEXTS)
def test_a_step_keeps_its_place_in_a_statement(tmp_path, code):
    text = f'# 1 "{SOURCE}"\nint main(void) {{ int rounds = 0; {code} __CPROVER_assert(rounds == {CONTEXTS[code]}, "rounds"); return 0; }}\n'
    assert _native(tmp_path, text) == ""
    assert _failures(tmp_path, whole_program(checked_text(tmp_path / "project", text, ())))[0] == []


@pytest.mark.parametrize("code", UNREAD_STEPS)
def test_a_step_of_an_enum_bit_field_whose_old_value_nobody_reads_does_not_abort_cbmc(tmp_path, code):
    text = f'# 1 "{SOURCE}"\nint main(void) {{ int rounds = 0; {ENUM_BIT_FIELD} {code} __CPROVER_assert(job.stage == {UNREAD_STEPS[code]}, "stage"); return 0; }}\n'
    assert _native(tmp_path, text) == ""
    assert _failures(tmp_path, whole_program(checked_text(tmp_path / "project", text, ())))[0] == []


@pytest.mark.parametrize("code", READ_STEPS)
def test_a_step_of_an_enum_bit_field_whose_old_value_is_read_stays_as_written(tmp_path, code):
    text = f'# 1 "{SOURCE}"\nint main(void) {{ int rounds = 0; {ENUM_BIT_FIELD} {code} return rounds; }}\n'
    assert "job.stage++" in whole_program(checked_text(tmp_path / "project", text, ()))
