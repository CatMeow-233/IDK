from __future__ import annotations

import ast
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

from leanc.foundation.reasons import Reason
from scripts.corpus_calls import REPO
from scripts.corpus_history import pins_path
from scripts.corpus_pins import GATE_SEPARATOR, Pin, PinsFormatError, load_pins

PACKAGE = "leanc"
TESTS = "tests"
RULE_ID_ARGUMENT = "rule_id"
RULE_CONSTANT = re.compile(r"(?:\w+_)?RULE(?:_ID)?")
CONSTANT_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
RULE_TABLE = re.compile(r"\w*RULES")
RULES_BY_KEY = re.compile(r"\w+_RULE_BY_\w+")
RULE_ID = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*")
LOWERCASE_WORD = re.compile(r"[a-z]+")
ID_FIELDS = frozenset({"rule_id", "property_id"})
TABLE_KEY = re.compile(r"[A-Z]+(?:_[A-Z]+)*")
NAMES_THE_GATE_OUTCOME_ONLY = frozenset(
    {Reason.GATE_FAILED, Reason.GATE_SKIPPED, Reason.GATE_INCONCLUSIVE, Reason.GATE_TIMEOUT, Reason.TOOL_ERROR}
)
EXIT_NAMED = 0
EXIT_UNNAMED = 1
EXIT_USAGE = 2

Constants = dict[str, set[str]]


def _parsed(directory: Path) -> Iterator[ast.Module]:
    for path in sorted(directory.rglob("*.py")):
        yield ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _texts(nodes: list[ast.expr | None], shape: re.Pattern[str]) -> list[str]:
    texts = [node.value for node in nodes if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    return [text for text in texts if shape.fullmatch(text)]


def _of_constant(name: str, value: ast.expr) -> list[str]:
    if isinstance(value, ast.Call) and CONSTANT_NAME.fullmatch(name):
        return _texts([argument.value for argument in value.keywords if argument.arg == RULE_ID_ARGUMENT], RULE_ID)
    return _texts([value], RULE_ID) if RULE_CONSTANT.fullmatch(name) else []


def _of_table(name: str, value: ast.expr) -> list[str]:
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
                for rule in _of_table(target.id, node.value):
                    found[rule] |= set()
                for rule in _of_constant(target.id, node.value):
                    found[rule].add(target.id)
    return found


def _words(tree: ast.AST) -> set[str]:
    words: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            words.update(node.value.split(GATE_SEPARATOR))
        elif isinstance(node, (ast.Name, ast.Attribute)):
            words.add(node.id if isinstance(node, ast.Name) else node.attr)
    return words


def _names_in(module: ast.Module) -> set[str]:
    compared = [words for node in ast.walk(module) if isinstance(node, ast.Compare) and (words := _words(node)) & ID_FIELDS]
    passed = [_words(node.value) for node in ast.walk(module) if isinstance(node, ast.keyword) and node.arg in ID_FIELDS]
    return {word for word in _words(module) if not LOWERCASE_WORD.fullmatch(word)}.union(*compared, *passed)


def files_naming(rules: Constants, tests: Path) -> Counter[str]:
    files = [_names_in(module) for module in _parsed(tests)]
    return Counter({rule: sum(not names.isdisjoint({rule, *constants}) for names in files) for rule, constants in rules.items()})


def projects_naming(pins: dict[str, Pin]) -> Counter[str]:
    return Counter(rule for pin in pins.values() for rule in {reason.partition(GATE_SEPARATOR)[2] for reason in pin.reasons or ()})


def main(repo: Path = REPO) -> int:
    try:
        projects = projects_naming(load_pins(pins_path(repo)))
    except PinsFormatError as exc:
        print(f"corpus_rules: {exc}", file=sys.stderr)
        return EXIT_USAGE
    rules = rule_ids(repo / PACKAGE)
    tests = files_naming(rules, repo / TESTS)
    unnamed = sorted(rule for rule in rules if not projects[rule] and not tests[rule])
    for rule in sorted(rules):
        print(f"{rule}: projects={projects[rule]} test-files={tests[rule]}")
    print(f"pinned, but no rule id of leanc: {', '.join(sorted(set(projects) - set(rules))) or 'none'}")
    print(f"without a corpus project: {', '.join(sorted(rule for rule in rules if not projects[rule])) or 'none'}")
    print(f"named by no project and no test: {', '.join(unnamed) or 'none'}")
    return EXIT_UNNAMED if unnamed else EXIT_NAMED


if __name__ == "__main__":
    raise SystemExit(main())
