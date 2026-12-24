from __future__ import annotations

import re
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from scripts.corpus_calls import (
    ONE_JOB_PER_VERIFY,
    REPO,
    CorpusInterrupted,
    children_stopped_on_signals,
    communicate,
    parser_with_jobs,
    run_parallel,
)
from scripts.gate.environment import command_env
from scripts.gate.junit import counts_of, read_suites

EXIT_NO_TEST_SELECTED = 5
SHARDS_PER_JOB = 4
ALONE = "alone"
BESIDE_OTHERS = f"not {ALONE}"
NODE_SEPARATOR = "::"
COLLECTED = re.compile(r"(\d+) tests? collected in .*")
CASE_TAG = "testcase"
SUITES_TAG = "testsuites"
WARNINGS_SUMMARY = re.compile(r"^=+ warnings summary =+$.*", re.MULTILINE | re.DOTALL)
WORK_PREFIX = "leanc-suite-"
SHOWN_OUTPUT_CHARS = 20000
SHOWN_TESTS = 5
DESCRIPTION = (
    "Run the test suite as several pytest processes: groups of whole files in parallel, then, with nothing beside "
    "them, the tests marked `alone`. exit 0 only if every process succeeds and the junit reports together hold "
    "exactly the tests that one plain `pytest --collect-only` lists."
)

CaseId = tuple[str, str]


@dataclass(frozen=True)
class Shard:
    name: str
    paths: tuple[str, ...]
    marks: str


@dataclass(frozen=True)
class ShardResult:
    suites: list[ElementTree.Element]
    problem: str | None


def collected_tests(listing: str) -> list[str] | str:
    lines = listing.splitlines()
    tests = [line for line in lines if NODE_SEPARATOR in line]
    announced = [int(match[1]) for line in lines if (match := COLLECTED.fullmatch(line))]
    if announced != [len(tests)] or len(set(tests)) != len(tests):
        return f"pytest --collect-only announced {announced} tests and listed {len(tests)}"
    return tests


def shards_of(files: list[str], jobs: int) -> list[Shard]:
    count = min(jobs * SHARDS_PER_JOB, len(files))
    return [Shard(f"{start + 1}-of-{count}", tuple(files[start::count]), BESIDE_OTHERS) for start in range(count)]


def case_id(test: str) -> CaseId:
    path, bracket, parameters = test.partition("[")
    file, *scope, name = path.split(NODE_SEPARATOR)
    module = file.removesuffix(".py").replace("/", ".")
    return ".".join([module, *scope]), name + bracket + parameters


def coverage_problems(tests: Iterable[str], suites: Iterable[ElementTree.Element]) -> list[str]:
    expected = Counter(case_id(test) for test in tests)
    ran = Counter((case.get("classname", ""), case.get("name", "")) for suite in suites for case in suite.iter(CASE_TAG))
    differences = {"collected but not run": expected - ran, "run but not collected, or run twice": ran - expected}
    return [
        f"{cases.total()} {label}: {', '.join(NODE_SEPARATOR.join(case) for case in sorted(cases)[:SHOWN_TESTS])}"
        for label, cases in differences.items()
        if cases
    ]


def shard_problem(exit_code: int, suites: list[ElementTree.Element] | str) -> str | None:
    if isinstance(suites, str):
        return f"exit {exit_code}, {suites}"
    counts = counts_of(suites)
    if counts.failures or counts.errors:
        return f"exit {exit_code}, {counts.failures} failed, {counts.errors} errors"
    nothing_selected = exit_code == EXIT_NO_TEST_SELECTED and counts.tests == 0
    return None if exit_code == 0 or nothing_selected else f"exit {exit_code}"


def run_pytest(root: Path, *arguments: str, timeout: float | None = None, **variables: str) -> tuple[int, str, str]:
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *arguments]
    return communicate(argv, command_env(root) | ONE_JOB_PER_VERIFY | variables, root, timeout, decode_errors="replace")


def _collect(root: Path, paths: list[str]) -> list[str] | str:
    code, out, err = run_pytest(root, "--collect-only", "--disable-warnings", *paths)
    return f"pytest --collect-only exit {code}\n{(out + err)[-SHOWN_OUTPUT_CHARS:]}" if code else collected_tests(out)


def _run_shard(root: Path, work: Path, shard: Shard) -> ShardResult:
    directory = work / shard.name
    directory.mkdir()
    report, temporary = directory / "junit.xml", directory / "tmp"
    started = time.monotonic()
    options = ("-m", shard.marks, f"--junitxml={report}", f"--basetemp={temporary}")
    code, out, err = run_pytest(root, *options, *shard.paths)
    seconds = time.monotonic() - started
    shutil.rmtree(temporary, ignore_errors=True)
    read = read_suites(report)
    suites = [] if isinstance(read, str) else read
    problem = shard_problem(code, read)
    shown = [problem, (out + err)[-SHOWN_OUTPUT_CHARS:]] if problem else WARNINGS_SUMMARY.findall(out)
    head = f"{'FAIL' if problem else 'PASS'} shard {shard.name} ({seconds:.1f}s) {counts_of(suites).tests} tests"
    print("\n".join([head, *shown]), flush=True)
    return ShardResult(suites, problem and f"shard {shard.name}: {problem}")


def _run_shards(root: Path, files: list[str], paths: list[str], jobs: int) -> list[ShardResult]:
    with tempfile.TemporaryDirectory(prefix=WORK_PREFIX, ignore_cleanup_errors=True) as td:
        run = partial(_run_shard, root, Path(td))
        return run_parallel(run, shards_of(files, jobs), jobs) + [run(Shard(ALONE, tuple(paths), ALONE))]


def run_suite(root: Path, jobs: int, paths: list[str], junit: Path | None) -> int:
    with children_stopped_on_signals():
        tests = _collect(root, paths)
        if isinstance(tests, str):
            print(f"SUITE FAIL {tests}")
            return 1
        files = list(dict.fromkeys(test.partition(NODE_SEPARATOR)[0] for test in tests))
        results = _run_shards(root, files, paths, jobs)
    suites = [suite for result in results for suite in result.suites]
    if junit:
        merged = ElementTree.Element(SUITES_TAG)
        merged.extend(suites)
        ElementTree.ElementTree(merged).write(junit, encoding="utf-8", xml_declaration=True)
    problems = [result.problem for result in results if result.problem] + coverage_problems(tests, suites)
    counts = counts_of(suites)
    summary = f"collected {len(tests)}, ran {counts.tests}, skipped {counts.skipped} in {root}"
    print(f"SUITE {'FAIL' if problems else 'PASS'} {summary}", *problems, sep="\n  ")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = parser_with_jobs(__file__, DESCRIPTION)
    parser.add_argument("--junitxml", type=Path, help="write one junit report that holds every test")
    parser.add_argument("paths", nargs="*", help="test files or directories (default: the whole suite)")
    args = parser.parse_args(argv)
    if any(NODE_SEPARATOR in path for path in args.paths):
        parser.error("a shard runs whole files: node ids are not supported")
    try:
        return run_suite(REPO, args.jobs, args.paths, args.junitxml)
    except CorpusInterrupted as exc:
        print(f"SUITE FAIL {exc}; children killed", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
