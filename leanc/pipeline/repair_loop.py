from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from leanc.foundation.errors import LeanCError, PatchError, ProviderError
from leanc.foundation.models import PolicyDecision, PolicyViolation, RepairRound, StageResult, VerificationResult
from leanc.foundation.redact import redact
from leanc.foundation.status import REPAIRABLE, Status, is_success
from leanc.foundation.workspace import Workspace
from leanc.llm.base import AttemptFeedback, RepairProposal, RepairRequest
from leanc.pipeline.attempt_feedback import (
    SPEC_REMEDY,
    accepted_note,
    approved_file_problems,
    attempt_feedback,
    history_entry,
    reverted_note,
)
from leanc.pipeline.controller import VERIFIED_INDUCTIVE_REASON, verify
from leanc.pipeline.freshness import changed_files, status_for_workspace
from leanc.pipeline.inductive_code_guard import (
    BLOCKED_CANDIDATE_DIR, InductiveCodeGuard, blocked_rounds_note, inductive_passed_only_by_cbmc,
)
from leanc.pipeline.repair_outlook import RULED_OUT, certainly_rejected
from leanc.pipeline.repair_progress import (
    all_gates_pass,
    contracts_only_round,
    diff_failures,
    goal_reached,
    is_improvement,
    proof_repairable,
)
from leanc.pipeline.write_back import write_back_sources
from leanc.repair.code_rules import code_rules
from leanc.repair.patch import (
    candidate_hash,
    changed_paths,
    diff_stats,
    make_unified_diff,
    proposal_to_contents,
)
from leanc.repair.policy import check_candidate
from leanc.specs.loader import spec_to_yaml
from leanc.specs.model import Spec
from leanc.toolchain.context import VerifyOptions, snapshot_files

log = logging.getLogger("leanc.repair")

PATCH_INVALID_RULE = "PATCH_INVALID"
STALLED_LOOP_NOTE = (
    "; the CBMC trace holds a loop whose last iterations changed nothing: check in the code whether it makes progress "
    "before raising the bound"
)
APPROVAL_LOST_NOTE = "; stopped early: the approval of the spec no longer holds, so no further candidate can be verified"
SAME_CODE_FAILED_NATIVELY = (
    "the compiled C code failed on an input that the inductive harness accepts, and no loop contract changes that: the C code "
    "or the harness must change"
)
CRLF = "\r\n"
LF = "\n"


@dataclass
class RepairOutcome:
    status: Status
    final: VerificationResult
    rounds: list[RepairRound] = field(default_factory=list)
    written_back: list[str] = field(default_factory=list)
    changed_during_run: list[str] = field(default_factory=list)
    message: str = ""


def _stalled_loop_note(vr: VerificationResult) -> str:
    unwind_failures = [entry for stage in vr.stages for entry in stage.details.get("unwind_failures", [])]
    return STALLED_LOOP_NOTE if any(entry.get("repeated_iterations") for entry in unwind_failures) else ""


def _unrepairable_outcome(initial: VerificationResult, max_rounds: int) -> RepairOutcome | None:
    if is_success(initial.status):
        return RepairOutcome(
            status=initial.status,
            final=initial,
            message=f"already verified{_success_scope(initial)}; no repair needed",
        )
    if all_gates_pass(initial):
        return RepairOutcome(
            status=initial.status,
            final=initial,
            message=(
                "every required gate passes; the spec has no formal verification gate, so the status is "
                f"{initial.status.value} (nothing to repair; add a formal gate to the spec for a verified result)"
            ),
        )
    if initial.status not in REPAIRABLE and not proof_repairable(initial):
        return RepairOutcome(
            status=initial.status,
            final=initial,
            message=(
                f"{initial.status.value} is not repairable by editing the code under test "
                "(it needs a human decision: approve the spec, adjust bounds in a new spec version, fix the toolchain, ...)"
                + _stalled_loop_note(initial)
            ),
        )
    if max_rounds <= 0:
        return RepairOutcome(
            status=initial.status, final=initial, message="repair disabled (max_rounds 0): status unchanged"
        )
    return None


@dataclass(frozen=True)
class _TrustedContext:
    headers: dict[str, str]
    harness: str | None
    tests: str | None
    protected_context: dict[str, str]


def _read_repair_inputs(spec: Spec, ws: Workspace) -> tuple[dict[str, str], _TrustedContext]:
    sources = {rel: ws.read_text(rel) for rel in spec.editable_paths() if ws.exists(rel)}
    headers = {h: ws.read_text(h) for h in spec.sources.headers if ws.exists(h)}
    harness_path = spec.verification.harness if spec.verification is not None else None
    harness = ws.read_text(harness_path) if harness_path and ws.exists(harness_path) else None
    driver = spec.tests.driver
    tests = ws.read_text(driver) if driver and ws.exists(driver) else None
    already_given = {*spec.sources.headers, driver, harness_path}
    protected_context = {p: ws.read_text(p) for p in spec.protected_paths() if p not in already_given and ws.exists(p)}
    return sources, _TrustedContext(headers, harness, tests, protected_context)


def _write_proposal(path: Path, proposal: RepairProposal) -> None:
    recorded = {
        "root_cause": proposal.root_cause,
        "rationale": proposal.rationale,
        "files": proposal.files,
        "patch": proposal.patch,
        "note": proposal.note,
    }
    path.write_text(redact(json.dumps(recorded, indent=2, ensure_ascii=False)), encoding="utf-8")


def _is_lf_patch_for_crlf_sources(patch: str | None, sources: dict[str, str]) -> bool:
    return bool(patch) and "\r" not in patch and any(CRLF in content for content in sources.values())


def _lf_view(sources: dict[str, str]) -> dict[str, str]:
    return {rel: content.replace(CRLF, LF) for rel, content in sources.items()}


def _restore_crlf_line_endings(candidate: dict[str, str], originals: dict[str, str]) -> None:
    for rel, content in list(candidate.items()):
        original = originals.get(rel)
        if original is not None and CRLF in original and CRLF not in content:
            candidate[rel] = content.replace(LF, CRLF)


def _candidate_from(proposal: RepairProposal, sources: dict[str, str]) -> dict[str, str]:
    base = _lf_view(sources) if _is_lf_patch_for_crlf_sources(proposal.patch, sources) else sources
    candidate = proposal_to_contents(proposal.files, proposal.patch, base)
    _restore_crlf_line_endings(candidate, sources)
    return candidate


def _patch_rejection(exc: PatchError) -> PolicyDecision:
    return PolicyDecision(allowed=False, violations=[PolicyViolation(rule=PATCH_INVALID_RULE, message=str(exc))])


def _record_candidate(rr: RepairRound, round_dir: Path, run_dir: Path, sources: dict[str, str], candidate: dict[str, str]) -> None:
    patch_file = round_dir / "patch.diff"
    patch_file.write_text(make_unified_diff(sources, candidate), encoding="utf-8")
    rr.patch_path = str(patch_file.relative_to(run_dir))
    rr.files_changed = changed_paths(sources, candidate)
    rr.lines_added, rr.lines_removed = diff_stats(sources, candidate)
    rr.candidate_hash = candidate_hash(candidate)


def _success_scope(vr: VerificationResult) -> str:
    return f" as VERIFIED_INDUCTIVE ({VERIFIED_INDUCTIVE_REASON})" if vr.status is Status.VERIFIED_INDUCTIVE else ""


def _save_sources(directory: Path, sources: dict[str, str]) -> None:
    for rel, content in sources.items():
        dest = directory / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")


class _RepairSession:
    def __init__(
        self,
        spec_path: Path,
        spec: Spec,
        project_root: Path,
        provider,
        initial: VerificationResult,
        sources: dict[str, str],
        trusted: _TrustedContext,
        run_dir: Path,
        options: VerifyOptions,
    ):
        self.spec_path = spec_path
        self.spec = spec
        self.project_root = project_root
        self.provider = provider
        self.trusted = trusted
        self.run_dir = run_dir
        self.options = options
        self.initial = initial
        self.best_vr = initial
        self.best_sources = sources
        self.base_run_id = initial.run_id
        self.seen = {candidate_hash(sources)}
        self.guard = InductiveCodeGuard.start(spec, initial, sources)
        self.spec_yaml = spec_to_yaml(spec)
        self.rounds: list[RepairRound] = []
        self.last_attempt: AttemptFeedback | None = None
        self.stopped_by: list[str] = []
        self.failed_natively: set[str] = set()
        self._note_a_native_failure(initial, sources)
        self.repair_dir = run_dir / "repair"
        self.repair_dir.mkdir(parents=True, exist_ok=True)

    def run(self, max_rounds: int) -> None:
        for number in range(1, max_rounds + 1):
            verified = self._round(number)
            self.stopped_by = [] if verified is None else self._lasting_problems(verified)
            approval_lost = verified is not None and verified.status is Status.SPEC_UNAPPROVED
            if self.stopped_by or approval_lost or (verified is not None and goal_reached(verified)):
                break

    def _lasting_problems(self, verified: VerificationResult) -> list[str]:
        problems = approved_file_problems(verified)
        if problems:
            return [*problems, SPEC_REMEDY]
        same_code_again = contracts_only_round(self.best_vr) and self._code_hash(self.best_sources) in self.failed_natively
        return [SAME_CODE_FAILED_NATIVELY] if same_code_again else []

    def _code_hash(self, sources: dict[str, str]) -> str:
        return candidate_hash({path: sources[path] for path in self.spec.sources.editable if path in sources})

    def _note_a_native_failure(self, vr: VerificationResult, sources: dict[str, str]) -> None:
        if inductive_passed_only_by_cbmc(vr):
            self.failed_natively.add(self._code_hash(sources))

    def _request(self, number: int) -> RepairRequest:
        return RepairRequest(
            requirement=self.spec.requirement,
            spec=self.spec,
            spec_yaml=self.spec_yaml,
            round=number,
            sources=dict(self.best_sources),
            headers=self.trusted.headers,
            harness=self.trusted.harness,
            tests=self.trusted.tests,
            diagnostics=[d for s in self.best_vr.stages for d in s.diagnostics],
            failures=self.best_vr.all_failures(),
            history=[history_entry(r) for r in self.rounds],
            protected_context=self.trusted.protected_context,
            reason_codes=list(self.best_vr.reason_codes),
            contracts_only=contracts_only_round(self.best_vr),
            code_rules=code_rules(self.spec, generation=False),
            last_attempt=self.last_attempt,
        )

    def _editable_only(self, candidate: dict[str, str]) -> dict[str, str]:
        return {rel: content for rel, content in candidate.items() if rel in self.spec.editable_paths()}

    def _round(self, number: int) -> VerificationResult | None:
        round_dir = self.repair_dir / f"round-{number}"
        round_dir.mkdir(parents=True, exist_ok=True)
        rr = RepairRound(round=number, provider=self.provider.info.name, status_before=self.best_vr.status)
        request = self._request(number)
        self.rounds.append(rr)
        candidate = self._candidate(rr, request, round_dir)
        if candidate is None:
            return None
        _record_candidate(rr, round_dir, self.run_dir, self.best_sources, candidate)
        if not self._admissible(rr, number, candidate):
            return None
        vr = verify(
            self.spec_path,
            project_root=self.project_root,
            options=self.options,
            run_dir=round_dir / "verify",
            run_id=f"{self.base_run_id}-r{number}",
            candidate=self._editable_only(candidate),
            spec=self.spec,
            give_up=self._give_up,
        )
        self._judge(rr, number, round_dir, vr, candidate)
        return vr

    def _give_up(self, stages: list[StageResult], gates_left: list[str]) -> str | None:
        hopeless = certainly_rejected(lambda vr: is_improvement(self.best_vr, vr), stages, gates_left)
        return RULED_OUT if hopeless else None

    def _candidate(self, rr: RepairRound, request: RepairRequest, round_dir: Path) -> dict[str, str] | None:
        try:
            proposal = self.provider.propose_patch(request)
        except ProviderError as exc:
            rr.note = f"provider error: {exc}"
            return None
        rr.root_cause = proposal.root_cause or ""
        rr.rationale = proposal.rationale or ""
        _write_proposal(round_dir / "proposal.json", proposal)
        if not proposal.files and not proposal.patch:
            rr.note = proposal.note or "provider returned no proposal"
            return None
        try:
            return _candidate_from(proposal, self.best_sources)
        except PatchError as exc:
            rr.note = f"patch could not be applied: {exc}"
            rr.policy = _patch_rejection(exc)
            return None

    def _admissible(self, rr: RepairRound, number: int, candidate: dict[str, str]) -> bool:
        decision = check_candidate(
            self.spec,
            self.best_sources,
            candidate,
            max_changed_lines=self.spec.repair.max_changed_lines,
            contracts_only=contracts_only_round(self.best_vr),
        )
        rr.policy = decision
        if not decision.allowed:
            rr.note = "rejected by repair policy: " + ", ".join(sorted({v.rule for v in decision.violations}))
            self._remember(rr, candidate, None)
            log.info("round %d rejected by policy: %s", number, rr.note)
            return False
        if rr.candidate_hash in self.seen:
            rr.note = "cycle detected: candidate identical to an earlier candidate; not re-verified"
            return False
        self.seen.add(rr.candidate_hash)
        if self._code_hash(candidate) in self.failed_natively:
            rr.note = f"not verified: {SAME_CODE_FAILED_NATIVELY}"
            return False
        return True

    def _judge(self, rr: RepairRound, number: int, round_dir: Path, vr: VerificationResult, candidate: dict[str, str]) -> None:
        rr.verification_path = str((round_dir / "verify" / "verification.json").relative_to(self.run_dir))
        rr.status_after = vr.status
        rr.fixed_failures, rr.introduced_failures = diff_failures(self.best_vr, vr)
        self._note_a_native_failure(vr, candidate)
        blocked = self.guard.blocked(self._editable_only(candidate), vr)
        if blocked is not None:
            rr.policy, rr.reverted = blocked, True
            _save_sources(round_dir / BLOCKED_CANDIDATE_DIR, self._editable_only(candidate))
            rr.note = f"rejected by repair policy after verification ({vr.status.value}): {blocked.violations[0].rule}"
        elif is_improvement(self.best_vr, vr):
            self.best_vr, self.best_sources = vr, self._editable_only(candidate)
            rr.note = accepted_note(vr)
        else:
            rr.reverted = True
            rr.note = reverted_note(rr, self.best_vr, vr)
        if rr.reverted:
            self._remember(rr, candidate, vr)
        else:
            self.last_attempt = None
        log.info("round %d: %s -> %s (%s)", number, rr.status_before, vr.status, rr.note)

    def _remember(self, rr: RepairRound, candidate: dict[str, str], vr: VerificationResult | None) -> None:
        diff = make_unified_diff(self.best_sources, candidate)
        if diff:
            self.last_attempt = attempt_feedback(rr, diff, self.best_vr, vr)

    def outcome(self, ws: Workspace, write_back: bool) -> RepairOutcome:
        if goal_reached(self.best_vr):
            return self._goal_outcome(ws, write_back)
        _save_sources(self.run_dir / "best-candidate", self.best_sources)
        approval_lost = bool(self.rounds) and self.rounds[-1].status_after is Status.SPEC_UNAPPROVED
        changed = changed_files(ws, self.initial, snapshot_files(self.spec)) if approval_lost else []
        message = (
            f"no verified candidate after {len(self.rounds)} round(s); best status {self.best_vr.status.value}; "
            f"workspace left unchanged{blocked_rounds_note(self.rounds)}"
            + (APPROVAL_LOST_NOTE if approval_lost else "")
            + (f"; changed while the run was working: {', '.join(changed)}" if changed else "")
            + (f"; stopped early: {'; '.join(self.stopped_by)}" if self.stopped_by else "")
        )
        return RepairOutcome(
            status=Status.REPAIR_EXHAUSTED, final=self.best_vr, rounds=self.rounds, changed_during_run=changed, message=message
        )

    def _write_back_refused(self, changed: list[str], verified_dir: Path) -> RepairOutcome:
        return RepairOutcome(
            status=status_for_workspace(self.best_vr.status, changed),
            final=self.best_vr,
            rounds=self.rounds,
            changed_during_run=changed,
            message=(
                f"{', '.join(changed)} changed while the run was working: nothing was written back and the workspace "
                f"is NOT verified; the repaired sources ({self.best_vr.status.value}) are in {verified_dir}"
            ),
        )

    def _goal_outcome(self, ws: Workspace, write_back: bool) -> RepairOutcome:
        verified_dir = self.run_dir / "verified-candidate"
        _save_sources(verified_dir, self.best_sources)
        changed = changed_files(ws, self.initial, self.spec.editable_paths()) if write_back else []
        if changed:
            return self._write_back_refused(changed, verified_dir)
        backup = self.run_dir / "backup" / "before-writeback"
        written = write_back_sources(ws, self.best_sources, backup) if write_back else []
        message = (
            f"verified after {len(self.rounds)} repair round(s){_success_scope(self.best_vr)}; verified sources "
            f"saved in {verified_dir}"
            if is_success(self.best_vr.status)
            else f"all required gates pass after {len(self.rounds)} repair round(s), but the spec has no formal gate: "
            f"status remains {self.best_vr.status.value}; sources saved in {verified_dir}"
        )
        return RepairOutcome(
            status=self.best_vr.status, final=self.best_vr, rounds=self.rounds, written_back=written, message=message
        )


def repair_loop(
    spec_path: Path,
    spec: Spec,
    project_root: Path,
    provider,
    initial: VerificationResult,
    *,
    run_dir: Path,
    options: VerifyOptions | None = None,
    max_rounds: int | None = None,
    write_back: bool = True,
) -> RepairOutcome:
    options = options or VerifyOptions()
    max_rounds = spec.repair.max_rounds if max_rounds is None else max_rounds
    ws = Workspace(project_root)
    unrepairable = _unrepairable_outcome(initial, max_rounds)
    if unrepairable is not None:
        return unrepairable
    changed = changed_files(ws, initial, snapshot_files(spec))
    if changed:
        message = f"repair not started: {', '.join(changed)} changed after the initial verification read it; run again"
        return RepairOutcome(status=initial.status, final=initial, changed_during_run=changed, message=message)
    try:
        sources, trusted = _read_repair_inputs(spec, ws)
    except LeanCError as exc:
        return RepairOutcome(status=initial.status, final=initial, message=f"cannot start repair: {exc}")
    session = _RepairSession(spec_path, spec, project_root, provider, initial, sources, trusted, run_dir, options)
    session.run(max_rounds)
    return session.outcome(ws, write_back)
