from __future__ import annotations

import logging
import posixpath
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any

from leanc.backends.clang import compile_command
from leanc.foundation.errors import LeanCError
from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.models import VerificationResult
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.foundation.text import safe_name
from leanc.foundation.workspace import Workspace
from leanc.pipeline.controller import MANDATORY_GATE_AFTER_COMPILE, verify
from leanc.rules.mutants import Mutant, source_mutants
from leanc.rules.stack_checks import STACK_FRAME_CHECK_FLAGS, stack_usage_path
from leanc.specs.model import GATE_ORDER, INDUCTIVE_GATE, Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context, stamp_snapshot

log = logging.getLogger("leanc.strength")

SPEC_STAGE = "spec"
BUILD_GATE = "compile"
DEFAULT_JUDGES = ("sanitizer", "cbmc")
EXPENSIVE_JUDGES = (INDUCTIVE_GATE, "wp", "lean")
FORMAL_JUDGES = ("cbmc", INDUCTIVE_GATE, "wp")
CANONICAL_OBJECT_FLAGS = ("-O2", "-g0", "-w")
FUNCTION_LISTING_FLAGS = (*STACK_FRAME_CHECK_FLAGS, "-Xclang", "-disable-llvm-passes")
C_ONLY = "leanc spec strength supports C specs only"
NO_JUDGE = "no gate to judge a changed program; name some of the spec's gates with --gates"
NOT_PASSING = "the current sources must pass every judging gate before changed programs can be compared with them"
NOTHING_TO_CHANGE = "no changed program can be made: Lean C recognises no function definition in the editable sources"
UNLISTED_FUNCTIONS = "clang could not list the compiled functions of"
PROJECT_CHANGED = "the project changed while leanc spec strength was working; run the command again"


class Verdict(str, Enum):
    SURVIVED = "survived"
    FORMAL_GATE_PASSED = "formal-gate-passed"
    NO_VERDICT = "no-verdict"
    CAUGHT = "caught"
    REFUSED = "refused"


class Stop(str, Enum):
    MUTANT_CAP = "max-mutants"
    TIME_BUDGET = "time-budget"


def judging_gates(spec: Spec, named: list[str] | None) -> list[str]:
    if spec.language.is_cpp:
        raise LeanCError(C_ONLY)
    unknown = set(named or ()) - set(spec.gates)
    if unknown:
        raise LeanCError(f"--gates names gates the spec does not require: {sorted(unknown)}")
    chosen = set(DEFAULT_JUDGES if named is None else named) & set(spec.gates) - {BUILD_GATE}
    if not chosen:
        raise LeanCError(NO_JUDGE)
    if INDUCTIVE_GATE in chosen:
        chosen.add("cbmc")
    return sorted(chosen, key=GATE_ORDER.index)


def _outcomes(result: VerificationResult) -> dict[str, str]:
    return {s.stage: s.outcome.value for s in result.stages if s.stage != SPEC_STAGE and s.outcome is not Outcome.SKIPPED}


def _verdict(outcomes: dict[str, str], judges: list[str]) -> Verdict:
    if any(outcomes.get(gate) != Outcome.PASS.value for gate in (BUILD_GATE, MANDATORY_GATE_AFTER_COMPILE)):
        return Verdict.REFUSED
    passed = [gate for gate in judges if outcomes.get(gate) == Outcome.PASS.value]
    if passed == judges:
        return Verdict.SURVIVED
    if any(gate in FORMAL_JUDGES for gate in passed):
        return Verdict.FORMAL_GATE_PASSED
    return Verdict.CAUGHT if Outcome.FAIL.value in outcomes.values() else Verdict.NO_VERDICT


def _mixed_order_key(mutant: Mutant) -> str:
    return sha256_bytes(f"{mutant.file}:{mutant.start}:{mutant.end}:{mutant.replacement}".encode("utf-8"))


def _file_and_name(function: str) -> tuple[str, str]:
    location, _, name = function.rpartition(":")
    return posixpath.normpath(location.rpartition(":")[0]), name


@dataclass(frozen=True)
class StrengthRun:
    spec_path: Path
    spec: Spec
    root: Path
    run_dir: Path
    options: VerifyOptions
    judges: list[str]
    max_mutants: int
    time_budget_s: float

    def measure(self) -> dict[str, Any]:
        deadline = time.monotonic() + self.time_budget_s
        ws = Workspace(self.root)
        sources = {rel: ws.read_text(rel) for rel in self.spec.sources.editable}
        baseline = self._verify(self.judges, sources)
        if _verdict(_outcomes(baseline), self.judges) is not Verdict.SURVIVED:
            raise LeanCError(f"{NOT_PASSING}: {self._what_did_not_pass(baseline)}")
        generated = [mutant for rel, text in sources.items() for mutant in source_mutants(rel, text)]
        if not generated:
            raise LeanCError(NOTHING_TO_CHANGE)
        judged: list[dict[str, Any]] = []
        dropped: Counter[str] = Counter(unchanged_object=0, not_built=0)
        stop: Stop | None = None
        with tempfile.TemporaryDirectory(dir=self.run_dir) as work:
            ctx = make_context(self.spec, self.root, Path(work), self.options)
            original = self._object_digest(ctx, sources)
            compiled = {function for rel in sources for function in self._compiled_functions(ctx, rel)}
            for mutant in sorted(generated, key=_mixed_order_key):
                stop = self._stop(len(judged), deadline)
                if stop is not None:
                    break
                changed = {**sources, mutant.file: mutant.text}
                digest = self._object_digest(ctx, changed)
                if digest is None:
                    dropped["not_built"] += 1
                elif digest == original:
                    dropped["unchanged_object"] += 1
                else:
                    judged.append(self._judge(mutant, changed, baseline))
        reached = {(record["file"], record["function"]) for record in judged if record["verdict"] != Verdict.REFUSED.value}
        return {
            **self._heading(baseline),
            "functions_not_judged": sorted(function for function in compiled if _file_and_name(function) not in reached),
            "generated": len(generated),
            **dropped,
            "not_started": len(generated) - dropped.total() - len(judged),
            "stopped_by": stop.value if stop else None,
            "mutants": sorted(judged, key=lambda record: (record["file"], record["line"], record["column"])),
        }

    def _stop(self, judged: int, deadline: float) -> Stop | None:
        if judged >= self.max_mutants:
            return Stop.MUTANT_CAP
        return Stop.TIME_BUDGET if time.monotonic() >= deadline else None

    def _verify(self, judges: list[str], sources: dict[str, str]) -> VerificationResult:
        with tempfile.TemporaryDirectory(dir=self.run_dir) as work:
            return verify(
                self.spec_path, project_root=self.root, options=replace(self.options, gates=[BUILD_GATE, *judges]), run_dir=work,
                candidate=sources, spec=self.spec,
            )

    def _object_digest(self, ctx: BackendContext, sources: dict[str, str]) -> str | None:
        for rel, text in sources.items():
            (ctx.snapshot_dir / rel).write_text(text, encoding="utf-8")
        stamp_snapshot(self.spec, ctx.snapshot_dir)
        objects = [self._compiled(ctx, rel, CANONICAL_OBJECT_FLAGS) for rel in sources]
        return sha256_bytes(b"".join(obj.read_bytes() for obj in objects if obj)) if all(objects) else None

    def _compiled_functions(self, ctx: BackendContext, rel: str) -> list[str]:
        obj = self._compiled(ctx, rel, FUNCTION_LISTING_FLAGS)
        if obj is None:
            raise LeanCError(f"{UNLISTED_FUNCTIONS} {rel}")
        listing = stack_usage_path(obj)
        rows = listing.read_text(encoding="utf-8", errors="replace").splitlines() if listing.is_file() else []
        return [row.partition("\t")[0] for row in rows]

    def _compiled(self, ctx: BackendContext, rel: str, flags: tuple[str, ...]) -> Path | None:
        output = ctx.build_dir / f"{safe_name(rel)}.o"
        limits = Limits(timeout_s=ctx.timeout(self.spec.compile.timeout_s))
        proc = ctx.run([*compile_command(ctx, rel, output), *flags], limits=limits)
        return output if proc.exit_code == 0 else None

    def _judge(self, mutant: Mutant, sources: dict[str, str], baseline: VerificationResult) -> dict[str, Any]:
        cheap = [gate for gate in self.judges if gate not in EXPENSIVE_JUDGES] or self.judges
        outcomes = self._judged_outcomes(cheap, sources, baseline)
        if cheap != self.judges and _verdict(outcomes, cheap) is Verdict.SURVIVED:
            outcomes = self._judged_outcomes(self.judges, sources, baseline)
        record = {
            "file": mutant.file,
            "line": mutant.line,
            "column": mutant.column,
            "function": mutant.function,
            "operator": mutant.operator.value,
            "before": mutant.before,
            "after": mutant.after,
            "verdict": _verdict(outcomes, self.judges).value,
            "outcomes": outcomes,
        }
        log.info("changed program: %s", record)
        return record

    def _judged_outcomes(self, judges: list[str], sources: dict[str, str], baseline: VerificationResult) -> dict[str, str]:
        result = self._verify(judges, sources)
        if self._fixed_part(result) != self._fixed_part(baseline):
            raise LeanCError(PROJECT_CHANGED)
        return _outcomes(result)

    def _fixed_part(self, result: VerificationResult) -> tuple[bool, dict[str, str]]:
        fixed = {rel: digest for rel, digest in result.source_hashes.items() if rel not in self.spec.sources.editable}
        return result.approval is not None and result.approval.approved, fixed

    def _heading(self, baseline: VerificationResult) -> dict[str, Any]:
        return {
            "spec_id": self.spec.spec_id,
            "version": self.spec.version,
            "spec_hash": baseline.spec_hash,
            "approved": baseline.approval is not None and baseline.approval.approved,
            "source_hashes": baseline.source_hashes,
            "gates": self.judges,
            "gates_not_asked": [gate for gate in self.spec.gates if gate not in (BUILD_GATE, *self.judges)],
        }

    def _what_did_not_pass(self, baseline: VerificationResult) -> str:
        needed = (SPEC_STAGE, BUILD_GATE, MANDATORY_GATE_AFTER_COMPILE, *self.judges)
        open_stages = [s for s in baseline.stages if s.stage in needed and s.outcome is not Outcome.PASS]
        return "; ".join(f"[{s.stage}] {s.outcome.value}: {s.summary}" for s in open_stages)
