from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

import yaml

from leanc import __version__
from leanc.foundation.errors import SpecError
from leanc.specs.loader import load_spec
from leanc.toolchain.environment import toolchain
from scripts.corpus_calls import (
    REPO,
    CorpusInterrupted,
    approve,
    children_stopped_on_signals,
    leanc,
    leanc_env,
    run_parallel,
)

DESCRIPTION = (
    "Run `leanc verify` and `leanc run --provider mock` on every examples/<name>/expected.yaml "
    "(throw-away LEANC_HOME) and compare the observed statuses with the expected ones. Examples with the wp gate run "
    "after the others, one at a time: a prover limit that counts wall-clock time must not depend on what runs beside it."
)
EXAMPLE_FAILURES = (OSError, RuntimeError, subprocess.SubprocessError, yaml.YAMLError)
SPEC_NAME = "spec.yaml"
WP_GATE = "wp"

Task = tuple[Path, str]


def detected_tools(payload: dict) -> list[str]:
    tools: set[str] = set()
    ver = payload.get("verification") or {}
    for f in ver.get("failures", []):
        if f.get("tool"):
            tools.add(f["tool"])
    return sorted(tools)


def _fresh_copy(ex: Path, dst: Path, env: dict[str, str]) -> Path:
    shutil.copytree(ex, dst, ignore=shutil.ignore_patterns(".leanc"))
    approve(dst / SPEC_NAME, env, dst)
    return dst


def _verify_shipped_sources(vdir: Path, env: dict[str, str]) -> dict:
    run = leanc(["verify", str(vdir / SPEC_NAME)], env, vdir)
    data = run.payload
    return {
        "status": data.get("status"),
        "exit_code": run.returncode,
        "seconds": round(run.seconds, 2),
        "detected_by": detected_tools(data),
        "stages": [
            {"stage": s.get("stage"), "outcome": s.get("outcome")}
            for s in (data.get("verification") or {}).get("stages", [])
        ],
    }


def _verify_variants(vdir: Path, exp: dict, env: dict[str, str]) -> dict:
    variants = {}
    for spec_name, vexp in (exp.get("variants") or {}).items():
        approve(vdir / spec_name, env, vdir)
        run = leanc(["verify", str(vdir / spec_name)], env, vdir)
        variants[spec_name] = {
            "status": run.payload.get("status"),
            "expected": vexp.get("verify"),
            "seconds": round(run.seconds, 2),
        }
    return variants


def _run_with_mock_provider(rdir: Path, env: dict[str, str]) -> dict:
    run = leanc(["run", str(rdir / SPEC_NAME), "--provider", "mock", "--regenerate"], env, rdir)
    rounds = run.payload.get("repair_rounds") or []
    return {
        "status": run.payload.get("status"),
        "exit_code": run.returncode,
        "seconds": round(run.seconds, 2),
        "repair_rounds": len(rounds),
        "rejected_rounds": [r["round"] for r in rounds if r.get("policy_allowed") is False],
        "violations": sorted({v for r in rounds for v in r.get("violations", [])}),
    }


def _matches_expectations(row: dict, exp: dict) -> bool:
    ok = row["verify"]["status"] == exp.get("verify") and row["run"]["status"] == exp.get("run")
    for v in row["variants"].values():
        ok = ok and v["status"] == v["expected"]
    if "detected_by" in exp and exp["detected_by"]:
        ok = ok and set(exp["detected_by"]).issubset(set(row["verify"]["detected_by"]))
    if "rejected_rounds" in exp:
        ok = ok and row["run"]["rejected_rounds"] == list(exp["rejected_rounds"])
    return ok


def _expectations(ex: Path) -> dict:
    return yaml.safe_load((ex / "expected.yaml").read_text(encoding="utf-8")) or {}


def _verify_part(ex: Path, work: Path) -> dict:
    env = leanc_env(work / "verify-homes" / ex.name)
    vdir = _fresh_copy(ex, work / "verify" / ex.name, env)
    return {"verify": _verify_shipped_sources(vdir, env), "variants": _verify_variants(vdir, _expectations(ex), env)}


def _run_part(ex: Path, work: Path) -> dict:
    env = leanc_env(work / "run-homes" / ex.name)
    return {"run": _run_with_mock_provider(_fresh_copy(ex, work / "run" / ex.name, env), env)}


PARTS: dict[str, Callable[[Path, Path], dict]] = {"verify": _verify_part, "run": _run_part}


def _attempt(work: Path, task: Task) -> dict | Exception:
    ex, part = task
    try:
        return PARTS[part](ex, work)
    except EXAMPLE_FAILURES as exc:
        return exc
    finally:
        print(f"{ex.name} {part} finished", file=sys.stderr, flush=True)


def _failed_example_row(ex: Path, exc: Exception) -> dict:
    return {
        "example": ex.name,
        "error": f"{type(exc).__name__}: {exc}",
        "match": False,
        "expected": {},
        "verify": {"status": None, "detected_by": []},
        "run": {"status": None, "repair_rounds": 0, "rejected_rounds": []},
        "variants": {},
    }


def render_md(rows: list[dict], meta: dict) -> str:
    lines = [
        "# Lean C experiment results",
        "",
        f"- date (UTC): {meta['date']}",
        f"- leanc: {meta['leanc_version']}; python {meta['python']}; {meta['platform']}",
        f"- tools: {meta['tools']}",
        "- provider for `run`: **mock** (fixed fixtures; NOT a measurement of LLM performance)",
        "",
        "| example | verify (expected) | detected by | run --provider mock (expected) | rounds | rejected rounds | match |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        e = r["expected"]
        lines.append(
            f"| {r['example']} | {r['verify']['status']} ({e.get('verify')}) | {', '.join(r['verify']['detected_by']) or '-'} "
            f"| {r['run']['status']} ({e.get('run')}) | {r['run']['repair_rounds']} | "
            f"{', '.join(map(str, r['run']['rejected_rounds'])) or '-'} | {'yes' if r['match'] else '**NO**'} |"
        )
        for spec_name, v in r["variants"].items():
            lines.append(f"| ↳ {r['example']}/{spec_name} | {v['status']} ({v['expected']}) | | | | | |")
    total = len(rows)
    good = sum(1 for r in rows if r["match"])
    lines += ["", f"**{good}/{total} examples match their expected statuses.**", ""]
    return "\n".join(lines)


def _row(ex: Path, outcomes: list[dict | Exception]) -> dict:
    row: dict = {"example": ex.name, "expected": {}}
    for outcome in outcomes:
        if isinstance(outcome, Exception):
            return _failed_example_row(ex, outcome)
        row |= outcome
    row["expected"] = _expectations(ex)
    row["match"] = _matches_expectations(row, row["expected"])
    return row


def _runs_alone(ex: Path) -> bool:
    try:
        specs = [SPEC_NAME, *(_expectations(ex).get("variants") or {})]
        return any(WP_GATE in load_spec(ex / name).gates for name in specs)
    except (SpecError, OSError, yaml.YAMLError):
        return True


def _run_all(examples: list[Path], jobs: int) -> list[dict]:
    runs_alone = {ex: _runs_alone(ex) for ex in examples}
    beside_others = [(ex, part) for ex in examples if not runs_alone[ex] for part in PARTS]
    alone = [(ex, part) for ex in examples if runs_alone[ex] for part in PARTS]
    with children_stopped_on_signals(), tempfile.TemporaryDirectory(prefix="leanc-exp-") as td:
        attempt = partial(_attempt, Path(td))
        outcomes = run_parallel(attempt, beside_others, jobs) + run_parallel(attempt, alone, 1)
    outcome_of = dict(zip(beside_others + alone, outcomes, strict=True))
    rows = [_row(ex, [outcome_of[ex, part] for part in PARTS]) for ex in examples]
    for row in rows:
        print(f"== {row['example']}")
        print(f"   verify={row['verify']['status']} run={row['run']['status']} match={row['match']}", flush=True)
    return rows


def _meta() -> dict:
    tc = toolchain()
    return {
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "leanc_version": __version__,
        "python": sys.version.split()[0],
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "tools": f"{tc.clang_version}; {tc.cbmc_version and 'cbmc ' + tc.cbmc_version}",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--examples", default=str(REPO / "examples"))
    ap.add_argument("--out", default=str(REPO / "experiments" / "results"))
    ap.add_argument("--only", nargs="*", help="run only these example names")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="leanc processes at the same time (wp examples: 1)")
    args = ap.parse_args()
    if args.jobs < 1:
        ap.error("--jobs must be at least 1")
    examples = sorted(p.parent for p in Path(args.examples).glob("*/expected.yaml"))
    if args.only:
        examples = [e for e in examples if e.name in set(args.only)]
    if not examples:
        print(f"no examples selected under {args.examples}; nothing was verified", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        rows = _run_all(examples, args.jobs)
    except CorpusInterrupted as exc:
        print(f"experiments: {exc}; children killed, no result written", file=sys.stderr)
        return exc.exit_code
    meta = _meta()
    (out / "results.json").write_text(json.dumps({"meta": meta, "results": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "results.md").write_text(render_md(rows, meta), encoding="utf-8")
    good = sum(1 for r in rows if r["match"])
    print(f"\n{good}/{len(rows)} examples match expected statuses; results in {out}")
    return 0 if good == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
