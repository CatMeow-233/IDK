from __future__ import annotations

import argparse
import ast
import os
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from scripts.corpus_calls import REPO, CorpusInterrupted, children_stopped_on_signals, communicate, run_parallel
from scripts.gate.environment import command_env

PYTEST = ("-m", "pytest", "-x", "-q", "--no-header", "--tb=no", "-p", "no:cacheprovider")
EXIT_TESTS_PASSED = 0
EXIT_TESTS_FAILED = 1
EXIT_COULD_NOT_RUN = 2
FAULT_TIMEOUT_S = 1200
MAX_TESTS_TRIED_FIRST = 40
MAX_ARGUMENT_CHARS = 2000
PACKAGE = "leanc"
SWITCH_MODULE = "refusal_switch"
KEPT = "kept"
OFF_VARIABLE = "LEANC_REFUSAL_OFF"
TRACE_VARIABLE = "LEANC_REFUSAL_TRACE"
SWITCH_SOURCE = f"""import os


def {KEPT}(refusal):
    trace = os.environ.get("{TRACE_VARIABLE}")
    if trace:
        with open(trace, "a", encoding="utf-8") as out:
            out.write(refusal + "\\t" + os.environ.get("PYTEST_CURRENT_TEST", "") + "\\n")
    return refusal != os.environ.get("{OFF_VARIABLE}")
"""
NOT_COPIED = shutil.ignore_patterns(".git", ".leanc", "__pycache__")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
COMPREHENSIONS = (ast.ListComp, ast.GeneratorExp)
SIMPLE_STATEMENTS = (ast.Return, ast.Expr, ast.Assign, ast.AugAssign)
BLOCK_FIELDS = ("body", "orelse", "finalbody", "handlers", "cases")
TEXT_TYPE = "str"
LIST_TYPE = "list"
SHOWN_OUTPUT_CHARS = 4000
DESCRIPTION = (
    "Switch off one refusal of the named leanc modules at a time, in a temporary copy of the tree, and print every "
    "refusal whose loss none of the named tests notices. exit 0: every refusal is noticed, 1: some are not, 2: "
    "the run says nothing (no refusal, a test that fails without a fault, or an interrupted run)."
)


def _builds_a_message(node: ast.AST) -> bool:
    return any(
        isinstance(part, ast.JoinedStr) or isinstance(part, ast.Constant) and isinstance(part.value, str) and " " in part.value.strip()
        for part in ast.walk(node)
    )


def _collected_messages(statement: ast.stmt) -> list[ast.ListComp | ast.GeneratorExp]:
    if not isinstance(statement, SIMPLE_STATEMENTS):
        return []
    return [node for node in ast.walk(statement) if isinstance(node, COMPREHENSIONS) and _builds_a_message(node.elt)]


@dataclass(frozen=True)
class _Function:
    name: str
    returns: str

    @classmethod
    def of(cls, node: ast.FunctionDef | ast.AsyncFunctionDef, scope: str) -> _Function:
        return cls(f"{scope}{node.name}", ast.unparse(node.returns) if node.returns else "")

    def refuses(self, statement: ast.stmt, guarded: bool) -> bool:
        if isinstance(statement, ast.Raise):
            return True
        if self.returns == TEXT_TYPE or not isinstance(statement, SIMPLE_STATEMENTS):
            return False
        if isinstance(statement, ast.Assign) and not guarded:
            return bool(_collected_messages(statement))
        return _builds_a_message(statement)


@dataclass
class _Planter:
    module: str
    refusals: list[str] = field(default_factory=list)

    def kept(self, function: _Function, node: ast.AST) -> ast.Call:
        name = f"{self.module}:{function.name}:{node.lineno}"
        part = sum(known.partition("#")[0] == name for known in self.refusals)
        self.refusals.append(f"{name}#{part + 1}" if part else name)
        return ast.Call(ast.Attribute(ast.Name(SWITCH_MODULE), KEPT), [ast.Constant(self.refusals[-1])], [])

    def guarded(self, function: _Function, test: ast.expr) -> ast.expr:
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
            return ast.BoolOp(ast.Or(), [self.guarded(function, part) for part in test.values])
        return ast.BoolOp(ast.And(), [test, self.kept(function, test)])

    def functions(self, owner: ast.Module | ast.ClassDef, scope: str = "") -> None:
        for node in owner.body:
            if isinstance(node, ast.ClassDef):
                self.functions(node, f"{scope}{node.name}.")
            elif isinstance(node, FUNCTIONS):
                self.block(node, _Function.of(node, scope))

    def block(self, owner: ast.AST, function: _Function) -> None:
        for name in BLOCK_FIELDS:
            block = getattr(owner, name, ())
            guarded = isinstance(owner, ast.If) and name == "body"
            for position, statement in enumerate(block):
                if isinstance(statement, FUNCTIONS):
                    self.block(statement, _Function.of(statement, f"{function.name}."))
                    continue
                if isinstance(statement, ast.If) and any(function.refuses(inner, True) for inner in statement.body):
                    statement.test = self.guarded(function, statement.test)
                elif not guarded and function.refuses(statement, False):
                    block[position] = self.switched(statement, function)
                self.block(statement, function)

    def switched(self, statement: ast.stmt, function: _Function) -> ast.stmt:
        if comprehensions := _collected_messages(statement):
            for generator in (comprehension.generators[-1] for comprehension in comprehensions):
                generator.ifs = [self.guarded(function, test) for test in generator.ifs] or [self.kept(function, generator.iter)]
            return statement
        nothing = [ast.Return(ast.List([]))] if function.returns.startswith(LIST_TYPE) else []
        return ast.If(self.kept(function, statement), [statement], nothing)


def planted(source: str, module: str) -> tuple[str, list[str]]:
    tree = ast.parse(source)
    planter = _Planter(module)
    planter.functions(tree)
    first = next(index for index, node in enumerate(tree.body) if not isinstance(node, ast.ImportFrom) or node.module != "__future__")
    tree.body.insert(first, ast.Import([ast.alias(SWITCH_MODULE)]))
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n", planter.refusals


def _pytest(root: Path, selection: list[str], timeout: float | None, **variables: str) -> tuple[int, str]:
    env = command_env(root) | variables
    try:
        code, out, err = communicate([sys.executable, *PYTEST, *selection], env, root, timeout, decode_errors="replace")
    except subprocess.TimeoutExpired:
        return EXIT_COULD_NOT_RUN, f"no result within {timeout} s"
    return code, out + err


def _tests_by_refusal(trace: Path) -> dict[str, list[str]]:
    tests: dict[str, dict[str, None]] = defaultdict(dict)
    for line in trace.read_text(encoding="utf-8").splitlines() if trace.exists() else ():
        refusal, _, current = line.partition("\t")
        tests[refusal][current.rpartition(" (")[0]] = None
    return {refusal: [test for test in found if test] for refusal, found in tests.items()}


def _why_unnoticed(root: Path, selection: list[str], tests: dict[str, list[str]], refusal: str) -> str | None:
    if refusal not in tests:
        return "not reached by any test"
    likely = [test for test in tests[refusal] if len(test) <= MAX_ARGUMENT_CHARS][:MAX_TESTS_TRIED_FIRST]
    code, output = _pytest(root, [*likely, *selection], FAULT_TIMEOUT_S, **{OFF_VARIABLE: refusal})
    if code == EXIT_TESTS_PASSED:
        return f"no test fails without it; {len(tests[refusal])} reach it"
    return None if code == EXIT_TESTS_FAILED else f"pytest exit {code}: {output[-SHOWN_OUTPUT_CHARS:]}"


def _is_noticed(root: Path, selection: list[str], tests: dict[str, list[str]], refusal: str) -> bool:
    why = _why_unnoticed(root, selection, tests, refusal)
    print(f"NOT NOTICED {refusal}: {why}" if why else f"noticed {refusal}", flush=True)
    return why is None


def _run(modules: list[str], selection: list[str], jobs: int, work: Path) -> int:
    root, trace = work / "tree", work / "trace.tsv"
    shutil.copytree(REPO, root, ignore=NOT_COPIED, symlinks=True)
    (root / f"{SWITCH_MODULE}.py").write_text(SWITCH_SOURCE, encoding="utf-8")
    refusals: list[str] = []
    for module in modules:
        text, found = planted((root / module).read_text(encoding="utf-8"), module)
        (root / module).write_text(text, encoding="utf-8")
        refusals.extend(found)
    code, output = _pytest(root, selection, None, **{TRACE_VARIABLE: str(trace)})
    tests = _tests_by_refusal(trace)
    if code != EXIT_TESTS_PASSED or not tests:
        print(f"{output[-SHOWN_OUTPUT_CHARS:]}\nREFUSAL FAULTS could not run: the tests fail or reach no refusal without a fault")
        return EXIT_COULD_NOT_RUN
    missed = run_parallel(partial(_is_noticed, root, selection, tests), refusals, jobs).count(False)
    print(f"REFUSAL FAULTS {len(refusals)} refusals, {missed} not noticed")
    return 1 if missed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.refusal_faults", description=DESCRIPTION)
    parser.add_argument("modules", nargs="+", help="paths of leanc modules, such as leanc/rules/acsl.py")
    parser.add_argument("--tests", nargs="+", required=True, help="pytest selections (files or node ids) that must notice")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="pytest processes at the same time")
    args = parser.parse_args(argv)
    known = {path.relative_to(REPO).as_posix() for path in (REPO / PACKAGE).rglob("*.py")}
    if unknown := [module for module in args.modules if module not in known]:
        parser.error(f"no module of {PACKAGE}/, as a path from the repository root: {', '.join(unknown)}")
    try:
        with children_stopped_on_signals(), tempfile.TemporaryDirectory(prefix="leanc-refusals-", ignore_cleanup_errors=True) as work:
            return _run(args.modules, args.tests, args.jobs, Path(work))
    except CorpusInterrupted as exc:
        print(f"REFUSAL FAULTS {exc}; children killed", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
