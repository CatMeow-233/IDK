from __future__ import annotations

import ast
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from scripts.corpus_calls import (
    REPO,
    CorpusInterrupted,
    children_stopped_on_signals,
    parser_with_jobs,
    run_parallel,
)
from scripts.sharded_suite import BESIDE_OTHERS, run_pytest

PYTEST_OPTIONS = ("-x", "--no-header", "--tb=no", "--keep-duplicates", "-m", BESIDE_OTHERS)
FAILED_TEST = ("FAILED ", "ERROR ")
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
COMPREHENSIONS = (ast.ListComp, ast.GeneratorExp)
SIMPLE_STATEMENTS = (ast.Return, ast.Expr, ast.Assign, ast.AugAssign)
BLOCK_FIELDS = ("body", "orelse", "finalbody", "handlers")
TEXT_TYPE = "str"
LIST_TYPE = "list"
SHOWN_OUTPUT_CHARS = 4000
SHOWN_TEST_CHARS = 200
DESCRIPTION = (
    "Switch off one refusal of the named leanc modules at a time, in a temporary copy of the tree, and print every "
    "refusal whose loss none of the named tests notices; tests marked `alone` do not run. exit 0: every refusal is "
    "noticed, by the test printed with it, 1: some are not, 2: the run says nothing (a module without a refusal, a "
    "test that fails without a fault, or an interrupted run)."
)


def _return_type(function: ast.FunctionDef) -> str:
    return ast.unparse(function.returns) if function.returns else ""


def _builds_a_message(node: ast.AST, helpers: frozenset[str] = frozenset()) -> bool:
    return any(
        isinstance(part, ast.JoinedStr)
        or isinstance(part, ast.Constant) and isinstance(part.value, str) and " " in part.value.strip()
        or isinstance(part, ast.Call) and ast.unparse(part.func).rpartition(".")[2] in helpers
        for part in ast.walk(node)
    )


def _message_helpers(tree: ast.Module) -> frozenset[str]:
    return frozenset(
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and _return_type(node) == TEXT_TYPE
        and any(isinstance(part, ast.Return) and _builds_a_message(part) for part in ast.walk(node))
    )


@dataclass(frozen=True)
class _Function:
    name: str
    returns: str

    @classmethod
    def of(cls, node: ast.FunctionDef, scope: str) -> _Function:
        return cls(f"{scope}{node.name}", _return_type(node))


@dataclass
class _Planter:
    module: str
    helpers: frozenset[str]
    refusals: list[str] = field(default_factory=list)

    def collected_messages(self, statement: ast.stmt) -> list[ast.ListComp | ast.GeneratorExp]:
        if not isinstance(statement, SIMPLE_STATEMENTS):
            return []
        return [
            node for node in ast.walk(statement)
            if isinstance(node, COMPREHENSIONS) and _builds_a_message(node.elt, self.helpers)
        ]

    def refuses(self, function: _Function, statement: ast.stmt, guarded: bool) -> bool:
        if isinstance(statement, ast.Raise):
            return True
        if function.returns == TEXT_TYPE or not isinstance(statement, SIMPLE_STATEMENTS):
            return False
        if isinstance(statement, ast.Assign) and not guarded:
            return bool(self.collected_messages(statement))
        return _builds_a_message(statement, self.helpers)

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
            elif isinstance(node, ast.FunctionDef):
                self.block(node, _Function.of(node, scope))

    def block(self, owner: ast.AST, function: _Function) -> None:
        for name in BLOCK_FIELDS:
            block = getattr(owner, name, ())
            guarded = isinstance(owner, ast.If) and name == "body"
            for position, statement in enumerate(block):
                if isinstance(statement, ast.FunctionDef):
                    self.block(statement, _Function.of(statement, f"{function.name}."))
                    continue
                if isinstance(statement, ast.If) and any(self.refuses(function, inner, True) for inner in statement.body):
                    statement.test = self.guarded(function, statement.test)
                elif not guarded and self.refuses(function, statement, False):
                    block[position] = self.switched(statement, function)
                self.block(statement, function)

    def switched(self, statement: ast.stmt, function: _Function) -> ast.stmt:
        if comprehensions := self.collected_messages(statement):
            for generator in (comprehension.generators[-1] for comprehension in comprehensions):
                generator.ifs = [self.guarded(function, test) for test in generator.ifs] or [self.kept(function, generator.iter)]
            return statement
        nothing = [ast.Return(ast.List([]))] if function.returns.startswith(LIST_TYPE) else []
        return ast.If(self.kept(function, statement), [statement], nothing)


def planted(source: str, module: str) -> tuple[str, list[str]]:
    tree = ast.parse(source)
    planter = _Planter(module, _message_helpers(tree))
    planter.functions(tree)
    after_future = (index for index, node in enumerate(tree.body) if not isinstance(node, ast.ImportFrom) or node.module != "__future__")
    tree.body.insert(next(after_future, len(tree.body)), ast.Import([ast.alias(SWITCH_MODULE)]))
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n", planter.refusals


def _pytest(root: Path, selection: list[str], timeout: float | None, **variables: str) -> tuple[int, str]:
    try:
        code, out, err = run_pytest(root, *PYTEST_OPTIONS, *selection, timeout=timeout, **variables)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return EXIT_COULD_NOT_RUN, str(exc)
    return code, out + err


def _tests_by_refusal(trace: Path) -> dict[str, list[str]]:
    tests: dict[str, dict[str, None]] = defaultdict(dict)
    for line in trace.read_text(encoding="utf-8").splitlines() if trace.exists() else ():
        refusal, _, current = line.partition("\t")
        tests[refusal][current.rpartition(" (")[0]] = None
    return {refusal: [test for test in found if test] for refusal, found in tests.items()}


def _verdict(root: Path, selection: list[str], tests: dict[str, list[str]], refusal: str) -> tuple[bool, str]:
    if refusal not in tests:
        return False, "not reached by any test"
    likely = [test for test in tests[refusal] if len(test) <= MAX_ARGUMENT_CHARS][:MAX_TESTS_TRIED_FIRST]
    code, output = _pytest(root, [*likely, *selection], FAULT_TIMEOUT_S, **{OFF_VARIABLE: refusal})
    if code == EXIT_TESTS_PASSED:
        return False, f"no test fails without it; {len(tests[refusal])} reach it"
    failed = [line for line in output.splitlines() if line.startswith(FAILED_TEST)]
    if code == EXIT_TESTS_FAILED and failed:
        return True, failed[0][:SHOWN_TEST_CHARS]
    return False, f"pytest exit {code}: {output[-SHOWN_OUTPUT_CHARS:]}"


def _is_noticed(root: Path, selection: list[str], tests: dict[str, list[str]], refusal: str) -> bool:
    noticed, why = _verdict(root, selection, tests, refusal)
    print(f"{'noticed' if noticed else 'NOT NOTICED'} {refusal}: {why}", flush=True)
    return noticed


def _run(modules: list[str], selection: list[str], jobs: int, work: Path) -> int:
    root, trace = work / "tree", work / "trace.tsv"
    shutil.copytree(REPO, root, ignore=NOT_COPIED, symlinks=True)
    (root / f"{SWITCH_MODULE}.py").write_text(SWITCH_SOURCE, encoding="utf-8")
    refusals: list[str] = []
    for module in modules:
        text, found = planted((root / module).read_text(encoding="utf-8"), module)
        print(f"{module}: {len(found)} refusals", flush=True)
        if not found:
            print(f"REFUSAL FAULTS could not run: this script finds no refusal in {module}")
            return EXIT_COULD_NOT_RUN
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
    parser = parser_with_jobs(__file__, DESCRIPTION)
    parser.add_argument("modules", nargs="+", help="paths of leanc modules, such as leanc/rules/acsl.py")
    parser.add_argument("--tests", nargs="+", required=True, help="pytest selections (files or node ids) that must notice")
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
