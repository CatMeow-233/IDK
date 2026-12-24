from __future__ import annotations

import ast
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

from leanc.foundation.reasons import Reason
from scripts.corpus_calls import REPO
from scripts.corpus_history import pins_path
from scripts.corpus_pins import GATE_SEPARATOR, Pin, load_pins

PACKAGE = "leanc"
TESTS = "tests"
RULE_ID_ARGUMENT = "rule_id"
RULE_CONSTANT = re.compile(r"(?:\w+_)?RULE(?:_ID)?")
RULE_TABLE = re.compile(r"\w*RULES")
RULES_BY_KEY = re.compile(r"\w+_RULE_BY_\w+")
RULE_ID = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*")
TABLE_KEY = re.compile(r"[A-Z]+(?:_[A-Z]+)*")
NAMES_THE_GATE_OUTCOME_ONLY = frozenset(
    {Reason.GATE_FAILED, Reason.GATE_SKIPPED, Reason.GATE_INCONCLUSIVE, Reason.GATE_TIMEOUT, Reason.TOOL_ERROR}
)
EXIT_NAMED = 0
EXIT_UNNAMED = 1

Constants = dict[str, set[str]]


def _parsed(directory: Path) -> Iterator[ast.Module]:
    for path in sorted(directory.rglob("*.py")):
        yield ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _texts(nodes: list[ast.expr | None], shape: re.Pattern[str]) -> list[str]:
    texts = [node.value for node in nodes if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    return [text for text in texts if shape.fullmatch(text)]


def _of_assignment(name: str, value: ast.expr) -> list[str]:
    if RULE_CONSTANT.fullmatch(name):
        return _texts([value], RULE_ID)
    if not isinstance(value, ast.Dict):
        return []
    if RULES_BY_KEY.fullmatch(name):
        return _texts(value.values, RULE_ID)
    return _texts(value.keys, TABLE_KEY) if RULE_TABLE.fullmatch(name) else []


def rule_ids(package: Path) -> Constants:
    found: Constants = defaultdict(set)
    for code in Reason:
        if code not in NAMES_THE_GATE_OUTCOME_ONLY:
            found[code.value].add(code.name)
    for node in (node for module in _parsed(package) for node in ast.walk(module)):
        if isinstance(node, ast.keyword) and node.arg == RULE_ID_ARGUMENT:
            for rule in _texts([node.value], RULE_ID):
                found[rule] |= set()
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        for target in targets:
            if isinstance(target, ast.Name) and node.value is not None:
                for rule in _of_assignment(target.id, node.value):
                    found[rule] |= {target.id} if RULE_CONSTANT.fullmatch(target.id) else set()
    return found


def _names_in(module: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            names.update(node.value.split(GATE_SEPARATOR))
        elif isinstance(node, (ast.Name, ast.Attribute)):
            names.add(node.id if isinstance(node, ast.Name) else node.attr)
    return names


def files_naming(rules: Constants, tests: Path) -> Counter[str]:
    files = [_names_in(module) for module in _parsed(tests)]
    return Counter({rule: sum(not names.isdisjoint({rule, *constants}) for names in files) for rule, constants in rules.items()})


def projects_naming(pins: dict[str, Pin]) -> Counter[str]:
    return Counter(rule for pin in pins.values() for rule in {reason.partition(GATE_SEPARATOR)[2] for reason in pin.reasons or ()})


def main(repo: Path = REPO) -> int:
    rules = rule_ids(repo / PACKAGE)
    projects, tests = projects_naming(load_pins(pins_path(repo))), files_naming(rules, repo / TESTS)
    unnamed = sorted(rule for rule in rules if not projects[rule] and not tests[rule])
    for rule in sorted(rules):
        print(f"{rule}: projects={projects[rule]} test-files={tests[rule]}")
    print(f"without a corpus project: {', '.join(sorted(rule for rule in rules if not projects[rule])) or 'none'}")
    print(f"named by no project and no test: {', '.join(unnamed) or 'none'}")
    return EXIT_UNNAMED if unnamed else EXIT_NAMED


if __name__ == "__main__":
    raise SystemExit(main())
