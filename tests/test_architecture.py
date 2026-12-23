from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ruleset.config import load_constraints
from scripts.ruleset.registry import RULES, check

REPO = Path(__file__).resolve().parent.parent
CONSTRAINTS = load_constraints(REPO)
MAX_SHOWN = 200
MAIN_GUARD = 'if __name__ == "__main__":\n'
EXIT_WITH_THE_RESULT = "    raise SystemExit(main())\n"


@pytest.mark.parametrize("rule", sorted(RULES))
def test_repository_satisfies_constraint(rule):
    violations = check(CONSTRAINTS, [rule])
    assert not violations, f"{len(violations)} violation(s):\n" + "\n".join(v.render() for v in violations[:MAX_SHOWN])


def test_every_command_of_scripts_exits_with_its_result():
    after_guard = {file.name: file.read_text(encoding="utf-8").partition(MAIN_GUARD)[2] for file in (REPO / "scripts").glob("*.py")}
    commands = {name: text for name, text in after_guard.items() if text}
    assert "sharded_suite.py" in commands and set(commands.values()) == {EXIT_WITH_THE_RESULT}, commands
