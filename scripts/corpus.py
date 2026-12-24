from __future__ import annotations

import argparse
import fnmatch
import json
import sys
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from leanc.foundation.errors import SpecError
from scripts.corpus_calls import (
    REPO,
    CorpusInterrupted,
    children_stopped_on_signals,
    parser_with_jobs,
    run_parallel,
    uses_wp,
)
from scripts.corpus_history import (
    PROJECTS_RELATIVE,
    CorpusUsageError,
    NoPinsAtRevision,
    base_commit,
    checked_path,
    pins_path,
    pins_text_at,
    rev_problem,
)
from scripts.corpus_pin_rules import lost_reasons, pin_changes
from scripts.corpus_pins import (
    Observation,
    Pin,
    PinsFormatError,
    differences,
    digest_difference,
    dump_pins,
    load_pins,
    observed_pin,
    parse_pins,
    pin_problem,
)
from scripts.corpus_run import SPEC_NAME, environment_problem, run_project
from scripts.corpus_tree import CorpusTreeError, name_problem, project_dirs, project_problems, tree_digest

DEFAULT_JOBS = 2
EXIT_PASS = 0
EXIT_DIFFERENCES = 1
EXIT_USAGE = 2
EXIT_PARTIAL = 3
WORK_PREFIX = "leanc-corpus-"
DESCRIPTION = (
    "Run every corpus project (fresh copy, fresh LEANC_HOME, spec approve --yes, verify --json) "
    "and compare digest, exit code, status and gate outcomes with tests/fixtures/corpus/pins.json. "
    "projects with the wp gate run after the others, one at a time. "
    "exit 0 full pass, 1 differences, 2 usage or environment problem, 3 partial run without differences."
)

Runner = Callable[[str, Path, Path], Observation]
EnvironmentCheck = Callable[[Path], str | None]


@dataclass(frozen=True)
class Difference:
    key: str
    message: str

    def line(self) -> str:
        return f"{self.key}: {self.message}"


@dataclass(frozen=True)
class RunRequest:
    globs: list[str] | None
    jobs: int
    as_json: bool
    write: bool


def matches(key: str, globs: list[str] | None) -> bool:
    return not globs or any(fnmatch.fnmatchcase(key, g) for g in globs)


def _check_globs(keys: list[str], globs: list[str] | None) -> None:
    dead = [g for g in globs or [] if not any(fnmatch.fnmatchcase(k, g) for k in keys)]
    if dead:
        raise CorpusUsageError(f"--only matches no corpus project: {', '.join(dead)}")


def _shown(key: str) -> str:
    return key if name_problem(key) is None else ascii(key)


def _problems(key: str, path: Path) -> list[str]:
    unusable_name = name_problem(key)
    if unusable_name is not None:
        return [f"set or project {unusable_name}"]
    return project_problems(path)


def _refuse_unsafe_projects(projects: dict[str, Path]) -> None:
    refused = [f"{_shown(key)}: {'; '.join(problems)}"
               for key, path in projects.items() if (problems := _problems(key, path))]
    if refused:
        raise CorpusUsageError("refused corpus projects (no *.py, top-level leanc, symlink, special file, "
                               "name not UTF-8 or not printable): " + " | ".join(refused))


def _report_progress(observation: Observation) -> None:
    verdict = observation.error or f"{observation.status} exit_code={observation.exit_code}"
    print(f"{observation.key} {verdict} ({observation.seconds:.0f}s)", file=sys.stderr, flush=True)


def _runs_alone(project: Path) -> bool:
    try:
        return uses_wp(project / SPEC_NAME)
    except SpecError:
        return False


def run_all(projects: dict[str, Path], runner: Runner, work: Path, jobs: int) -> list[Observation]:
    def one(key: str) -> Observation:
        observation = runner(key, projects[key], work)
        _report_progress(observation)
        return observation

    alone = [key for key in sorted(projects) if _runs_alone(projects[key])]
    beside_others = [key for key in sorted(projects) if key not in alone]
    observations = run_parallel(one, beside_others, jobs) + run_parallel(one, alone, 1)
    return sorted(observations, key=lambda observation: observation.key)


def _emit(lines: list[str], summary: str, as_json: bool, payload: dict) -> None:
    if as_json:
        print(json.dumps({**payload, "lines": lines, "summary": summary}, indent=2))
        return
    for line in lines:
        print(line)
    print(summary)


def check_pin_changes(repo: Path, rev: str, as_json: bool) -> int:
    pins_file = pins_path(repo)
    if not pins_file.is_file():
        raise CorpusUsageError(f"no pins file {pins_file}")
    new = load_pins(pins_file)
    commit = base_commit(repo, rev)
    try:
        old_text = pins_text_at(repo, rev, commit)
    except NoPinsAtRevision as exc:
        line = f"needs owner decision: {exc}"
        if as_json:
            print(json.dumps({"changes": [], "lines": [line], "summary": line}, indent=2))
        else:
            print(line)
        return EXIT_DIFFERENCES
    old = parse_pins(old_text, complete=False)
    changes = pin_changes(old, new) + lost_reasons(old, new)
    decisions = [c for c in changes if not c.allowed]
    allowed = len(changes) - len(decisions)
    summary = (
        f"PIN CHANGES FAIL owner-decisions={len(decisions)} allowed={allowed}"
        if decisions
        else f"PIN CHANGES PASS allowed={allowed}"
    )
    lines = [f"{'allowed' if c.allowed else 'needs owner decision'}: {c.key}: {c.reason}" for c in changes]
    _emit(lines, summary, as_json, {"changes": [asdict(c) for c in changes]})
    return EXIT_DIFFERENCES if decisions else EXIT_PASS


def summary_line(found: list[Difference], projects: int, globs: list[str] | None) -> str:
    if globs:
        return f"CORPUS PARTIAL differences={len(found)} projects={projects} only={','.join(globs)}"
    if found:
        return f"CORPUS FAIL differences={len(found)} projects={projects}"
    return f"CORPUS PASS projects={projects}"


def _observation_json(observation: Observation) -> dict:
    return {
        "exit_code": observation.exit_code,
        "status": observation.status,
        "gates": [[g.stage, g.outcome] for g in observation.gates],
        "reasons": list(observation.reasons),
        "error": observation.error,
        "seconds": round(observation.seconds, 2),
    }


def _load_current_pins(pins_file: Path, write: bool) -> dict[str, Pin]:
    if pins_file.is_file():
        return parse_pins(pins_file.read_text(encoding="utf-8"), complete=False) if write else load_pins(pins_file)
    if write:
        return {}
    raise CorpusUsageError(f"no pins file {pins_file}")


@dataclass(frozen=True)
class Selection:
    projects: dict[str, Path]
    digests: dict[str, str]
    orphans: list[str]


def _select(repo: Path, pins: dict[str, Pin], globs: list[str] | None) -> Selection:
    every = project_dirs(checked_path(repo, PROJECTS_RELATIVE))
    _check_globs(sorted(every), globs)
    _refuse_unsafe_projects(every)
    projects = {k: p for k, p in every.items() if matches(k, globs)}
    orphans = sorted(k for k in pins if k not in every and matches(k, globs))
    if not projects and not orphans:
        raise CorpusUsageError("no corpus project selected")
    return Selection(projects, {k: tree_digest(p) for k, p in projects.items()}, orphans)


def _digest_differences(selection: Selection, pins: dict[str, Pin]) -> list[Difference]:
    return [
        Difference(key, f"{message}: project files changed, not run")
        for key in sorted(selection.projects)
        if (message := digest_difference(pins.get(key), selection.digests[key])) is not None
    ]


def _new_pins(pins: dict[str, Pin], observations: list[Observation], selection: Selection) -> dict[str, Pin]:
    kept = {key: pin for key, pin in pins.items() if key not in selection.orphans}
    return kept | {o.key: observed_pin(o, pins.get(o.key), selection.digests[o.key]) for o in observations}


def _write_lines(pins: dict[str, Pin], new_pins: dict[str, Pin]) -> list[str]:
    return [f"pin written: {c.key}: {c.reason}" for c in pin_changes(pins, new_pins)]


def _write(request: RunRequest, pins_file: Path, pins: dict[str, Pin], run: RunResult) -> int:
    new_pins = _new_pins(pins, run.observations, run.selection)
    errors = [o for o in run.observations if o.error is not None]
    invalid = [f"invalid pin: {problem}" for o in run.observations
               if o.error is None and (problem := pin_problem(o.key, new_pins[o.key])) is not None]
    if errors or invalid:
        lines = run.lines + invalid + [f"pins not written: {len(errors)} project(s) without a result, "
                                       f"{len(invalid)} invalid entr{'y' if len(invalid) == 1 else 'ies'}"]
        _emit(lines, summary_line(run.found, len(run.selection.projects), request.globs), request.as_json, run.payload)
        return EXIT_DIFFERENCES
    lines = _write_lines(pins, new_pins)
    pins_file.write_text(dump_pins(new_pins), encoding="utf-8")
    incomplete = [f"still incomplete: {problem}" for key in sorted(new_pins) if (problem := pin_problem(key, new_pins[key])) is not None]
    summary = f"CORPUS PINS WRITTEN changed={len(lines)} projects={len(run.selection.projects)}"
    _emit(lines + incomplete, f"{summary} incomplete={len(incomplete)}" if incomplete else summary, request.as_json, run.payload)
    return EXIT_DIFFERENCES if incomplete else EXIT_PASS


@dataclass(frozen=True)
class RunResult:
    selection: Selection
    observations: list[Observation]
    found: list[Difference]
    lines: list[str]
    payload: dict


def _run(request: RunRequest, runner: Runner, check_environment: EnvironmentCheck, repo: Path,
         pins: dict[str, Pin]) -> RunResult:
    selection = _select(repo, pins, request.globs)
    skipped = [] if request.write else _digest_differences(selection, pins)
    to_run = {k: p for k, p in selection.projects.items() if k not in {d.key for d in skipped}}
    with children_stopped_on_signals(), tempfile.TemporaryDirectory(prefix=WORK_PREFIX) as td:
        problem = check_environment(Path(td))
        if problem:
            raise CorpusUsageError(problem)
        observations = run_all(to_run, runner, Path(td), request.jobs)
    found = skipped + [Difference(o.key, m) for o in observations for m in differences(pins.get(o.key), o)]
    found += [Difference(key, "pin without a project") for key in selection.orphans]
    found.sort(key=lambda d: d.key)
    payload = {"observations": {o.key: _observation_json(o) for o in observations}}
    return RunResult(selection, observations, found, [d.line() for d in found], payload)


def run_corpus(request: RunRequest, runner: Runner, check_environment: EnvironmentCheck, repo: Path) -> int:
    pins_file = pins_path(repo)
    pins = _load_current_pins(pins_file, request.write)
    run = _run(request, runner, check_environment, repo, pins)
    if request.write:
        return _write(request, pins_file, pins, run)
    _emit(run.lines, summary_line(run.found, len(run.selection.projects), request.globs), request.as_json, run.payload)
    if run.found:
        return EXIT_DIFFERENCES
    return EXIT_PARTIAL if request.globs else EXIT_PASS


def _parser() -> argparse.ArgumentParser:
    ap = parser_with_jobs(__file__, DESCRIPTION, DEFAULT_JOBS)
    ap.add_argument("--only", action="append", metavar="GLOB", help="<set>/<project> glob; repeatable")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-pins", action="store_true")
    ap.add_argument("--pin-changes-since", metavar="REV")
    return ap


def _usage_problem(args: argparse.Namespace) -> str | None:
    if args.pin_changes_since is None:
        return None
    if args.write_pins or args.only:
        return "--pin-changes-since takes no --write-pins or --only"
    return rev_problem(args.pin_changes_since)


def main(
    argv: list[str] | None = None,
    *,
    runner: Runner = run_project,
    check_environment: EnvironmentCheck = environment_problem,
    repo: Path = REPO,
) -> int:
    args = _parser().parse_args(argv)
    problem = _usage_problem(args)
    try:
        if problem:
            raise CorpusUsageError(problem)
        if args.pin_changes_since is not None:
            return check_pin_changes(repo, args.pin_changes_since, args.json)
        request = RunRequest(args.only, args.jobs, args.json, args.write_pins)
        return run_corpus(request, runner, check_environment, repo)
    except (CorpusUsageError, CorpusTreeError, PinsFormatError) as exc:
        print(f"corpus: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except CorpusInterrupted as exc:
        print(f"corpus: {exc}; children killed, work directory removed", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
