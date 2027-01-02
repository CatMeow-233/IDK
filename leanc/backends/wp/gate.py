from __future__ import annotations

import os
import re
from dataclasses import replace
from pathlib import Path

from leanc.backends.cbmc.entered_files import read_include_list
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.text_agreement import ENTERED_FILES_RULE_ID
from leanc.backends.wp.annotation_pass import annotation_pass_problem, kept_annotation_pass
from leanc.backends.wp.argv import (
    INT_ENUM_TYPES,
    RTE_CLASSES,
    RTE_EXTRA_CHECK_DESCRIPTIONS,
    prover_parallelism,
    prover_timeout,
    rte_flags,
    shell_unsafe_preprocessor_argument,
    shell_unsafe_temp_dir,
)
from leanc.backends.wp.assumed_properties import list_assumed_properties
from leanc.backends.wp.build_target import query_build_target
from leanc.backends.wp.clang_agreement import UnitTexts, disagreement_with_clang
from leanc.backends.wp.compile_flags import COMPILE_FLAGS_DETAIL, classify_wp_compile_flags
from leanc.backends.wp.console import warning_facts
from leanc.backends.wp.contract_replay import disagreements_with_runs
from leanc.backends.wp.corrections import compile_corrections
from leanc.backends.wp.entered_files import (
    ENTERED_FILES_CONSEQUENCE, FRAMA_C_TEXT_DIR, clang_trace_argv, entered_files_problem, frama_c_unit_files, include_list_path,
    kept_text, reserved_name_problem, without_macro_lines,
)
from leanc.backends.wp.failures import (
    CONTRACT_NOT_APPLIED_RULE,
    SourceLines,
    contract_not_applied_failure,
    failure_diagnostic,
    missing_clause_diagnostics,
    model_gap_failures,
    refuted_goal_failure,
    smoke_test_failure,
    unproved_goal_failure,
    unreachable_code_failures,
)
from leanc.backends.wp.frama_c_warnings import warning_gap
from leanc.backends.wp.framac_run import FramaCRun
from leanc.backends.wp.gate_state import STAGE, WpGate
from leanc.backends.wp.goals import ContractApplication, contract_application
from leanc.backends.wp.installation import (
    extra_read_only_mounts,
    is_automatic_prover,
    prover_executable,
    tool_path,
    why3_config_provers,
)
from leanc.backends.wp.library_contracts import library_contract_gaps
from leanc.backends.wp.misread_text import literals_rounded_twice, misread_contracts
from leanc.backends.wp.model_gaps import (
    MODEL_GAPS_DETAIL, ModelGap, enums_read_as_one, gap_details, gaps_in_code, misread_enum_constants, overridden_initializers,
    read_types, words_read_differently,
)
from leanc.backends.wp.smoke_evidence import repeat_smoke_tests
from leanc.backends.wp.syntax_trees import project_declarations
from leanc.backends.wp.verdict import ProofEvidence, Verdict, excerpt, final_verdict, first_stop
from leanc.foundation.models import StageResult
from leanc.foundation.redact import redact
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.lang.c_lexer import CSource
from leanc.rules.acsl import acsl_violations, find_annotations, target_contracts
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.enum_operands import EnumReading, names_an_enum_type
from leanc.rules.include_trace import without_directive_trace
from leanc.toolchain.context import BackendContext
from leanc.toolchain.framac import INSTALL_HINT, MIN_FRAMAC_MAJOR, find_framac, framac_version_key
from leanc.toolchain.tools import tool_version

MAX_OUTPUT_BYTES = 32 * 1024 * 1024
MAX_FILE_MB = 1024
WHY3_DETECT_TIMEOUT_S = 60.0
MAX_NOTED_ACSL_VIOLATIONS = 10
MAX_WHY3_ERROR_TAIL = 300
MACRO_DEFINITION_RE = re.compile(r"^#define .*", re.MULTILINE)
UNREAD_TEXT_CONSEQUENCE = "so a side effect that a later initializer overrides would go unseen; no verdict"
NON_AUTOMATIC_PROVER_ADVICE = (
    "which is not an automatic prover that WP starts (script replay / interactive provers could reuse proofs not "
    "produced by this run; qed is WP's own simplifier, which always runs and tries no smoke test); use e.g. alt-ergo, "
    "z3, cvc5"
)


def _untrusted_acsl(ctx: BackendContext, snapshot: Path, headers: dict[str, str]) -> list[str]:
    found: list[str] = []
    for rel in ctx.spec.sources.editable:
        source = CSource((snapshot / rel).read_text(encoding="utf-8", errors="replace"))
        for rule, message, offset in acsl_violations(ctx.spec, source, headers):
            found.append(f"{rel}:{source.line_of(offset)}: {rule}: {message}")
    return found


class _WpRun(WpGate):
    model_gaps: list[ModelGap]

    def __init__(self, ctx: BackendContext):
        super().__init__(ctx)
        self.clang_texts: dict[str, str] = {}
        self.unit_texts: list[UnitTexts] = []
        self.enum_readings: dict[str, list[EnumReading]] = {}

    def decide(self) -> Verdict:
        stop = first_stop(
            self._check_spec,
            self._locate_framac,
            self._check_provers,
            self._read_inputs,
            self._check_reserved_names,
            self._find_approved_contract,
            self._reject_untrusted_acsl,
            self._prepare_run,
            self._detect_why3_provers,
            lambda: compile_corrections(self),
            self._classify_compile_flags,
            self._read_syntax_trees,
            self._preprocess_with_clang,
            self._read_clang_code,
        )
        return stop or self._decide_from_runs()

    def _decide_from_runs(self) -> Verdict:
        proof = FramaCRun(self)
        stop = first_stop(proof.execute, lambda: self._read_clang_texts(proof), proof.read_report)
        if stop is not None:
            return stop
        self._record_warning_facts(proof)
        self._record_model_gaps(proof)
        evidence = ProofEvidence(
            target=self.target,
            tally=proof.tally,
            console=proof.console,
            failures=self.failures,
            missing_specification=self.details["missing_specification"],
            model_gaps=[str(gap) for gap in self.model_gaps],
            contract=self._report_failures(proof),
            require_termination=self.wp.require_termination,
            provers=list(self.wp.provers),
        )
        verdict = final_verdict(evidence)
        if verdict.outcome is not Outcome.PASS:
            return verdict
        verdict = self._compare_with_clang(proof) or repeat_smoke_tests(self, proof) or final_verdict(evidence)
        if verdict.outcome is not Outcome.PASS:
            return verdict
        annotation_passes = {unit.source: unit.annotation_pass for unit in self.unit_texts}
        verdict = self._judge_library_contracts(evidence, list(annotation_passes.values()))
        if verdict.outcome is not Outcome.PASS:
            return verdict
        return self._verdict_with_gaps(evidence, disagreements_with_runs(self, annotation_passes))

    def _judge_library_contracts(self, evidence: ProofEvidence, annotation_passes: list[str]) -> Verdict:
        assumed = list_assumed_properties(self, annotation_passes)
        self.details["assumed_properties"] = assumed
        return self._verdict_with_gaps(evidence, library_contract_gaps(self, assumed, annotation_passes))

    def _verdict_with_gaps(self, evidence: ProofEvidence, gaps: list[ModelGap]) -> Verdict:
        self.details[MODEL_GAPS_DETAIL] = gap_details(self, gaps)
        self._add_model_gap_failures(gaps)
        return final_verdict(replace(evidence, model_gaps=[str(gap) for gap in gaps]))

    def _add_model_gap_failures(self, gaps: list[ModelGap]) -> None:
        failures = model_gap_failures(gaps, self.details["raw"]["wp_log"])
        self.failures += failures
        self.diagnostics += [failure_diagnostic(failure, gap.rule_id) for failure, gap in zip(failures, gaps, strict=True)]

    def _check_spec(self) -> Verdict | None:
        if self.wp is None:
            return Verdict(Outcome.ERROR, "the spec has no 'wp' section")
        if self.spec.language.is_cpp:
            return Verdict(Outcome.ERROR, "Frama-C/WP supports C only; the spec is C++")
        return None

    def _classify_compile_flags(self) -> Verdict | None:
        target, invocations = query_build_target(self.ctx, STAGE)
        self.invocations += invocations
        self.compile_flags = classify_wp_compile_flags(self.spec.compile.flags, target)
        self.details[COMPILE_FLAGS_DETAIL] = self.compile_flags.details()
        return None

    def _read_syntax_trees(self) -> Verdict | None:
        declarations = project_declarations(self)
        if isinstance(declarations, Verdict):
            return declarations
        self.declarations = declarations
        try:
            self.code_gaps += gaps_in_code(self, declarations)
        except RefusedCode as unreadable:
            return Verdict(Outcome.ERROR, f"the enum constants of the code cannot be read ({unreadable}); no verdict")
        return None

    def _locate_framac(self) -> Verdict | None:
        fc = find_framac()
        if fc is None:
            return Verdict(
                Outcome.ERROR,
                f"frama-c executable not found ({INSTALL_HINT}); deductive verification was not performed",
            )
        self.fc = fc
        version = tool_version(fc.real, "-version")
        self.details["frama_c"] = fc.frama_c
        self.details["frama_c_version"] = version
        if framac_version_key(version)[0] < MIN_FRAMAC_MAJOR:
            return Verdict(
                Outcome.ERROR,
                f"{fc.frama_c} reports version {version or '(unknown)'}; Frama-C >= "
                f"{MIN_FRAMAC_MAJOR} is required ({INSTALL_HINT})",
            )
        return None

    def _check_provers(self) -> Verdict | None:
        fc = self.fc
        self.details["why3"] = fc.why3
        if fc.why3:
            self.details["why3_version"] = tool_version(fc.why3, "--version")
        for prover in self.wp.provers:
            if not is_automatic_prover(prover):
                return Verdict(Outcome.ERROR, f"wp.provers contains {prover!r}, {NON_AUTOMATIC_PROVER_ADVICE}", rule_ids=("non-automatic-prover",))
            executable = prover_executable(fc, prover)
            if executable:
                self.details["prover_versions"][prover] = tool_version(executable, "--version")
        return None

    def _read_inputs(self) -> Verdict | None:
        sources = self.spec.sources
        missing: list[str] = []
        for header in sources.headers:
            path = self.snapshot / header
            if path.is_file():
                self.headers[header] = path.read_text(encoding="utf-8", errors="replace")
            else:
                missing.append(header)
        missing += [rel for rel in sources.editable if not (self.snapshot / rel).is_file()]
        if missing:
            return Verdict(
                Outcome.ERROR, f"cannot run Frama-C/WP: missing input file(s) in the snapshot: {', '.join(missing)}"
            )
        return None

    def _find_approved_contract(self) -> Verdict | None:
        self.contracts = [c for c in target_contracts(self.target, self.headers) if c.has_obligations]
        self.details["contract"] = [
            {"file": c.file, "line": c.line, "clauses": c.clauses, "behaviors": c.behaviors} for c in self.contracts
        ]
        if self.contracts:
            return None
        return Verdict(
            Outcome.INCONCLUSIVE,
            f"no approved ACSL contract: no prototype of {self.target}() in the protected headers "
            f"({', '.join(self.spec.sources.headers) or 'none'}) carries an ACSL contract with ensures/assigns "
            "clauses, so there is nothing to prove (the contract must be part of the approved spec)",
            rule_ids=("no-approved-contract",),
        )

    def _reject_untrusted_acsl(self) -> Verdict | None:
        untrusted = _untrusted_acsl(self.ctx, self.snapshot, self.headers)
        if not untrusted:
            return None
        self.details["notes"].append(
            "untrusted ACSL in editable sources: " + "; ".join(untrusted[:MAX_NOTED_ACSL_VIOLATIONS])
        )
        return Verdict(
            Outcome.INCONCLUSIVE,
            f"the editable sources contain ACSL that could add unproved assumptions ({excerpt(untrusted)}); WP was "
            "not run because its verdict could not be trusted (the integrity gate reports these violations)",
            rule_ids=("untrusted-acsl",),
        )

    def _check_reserved_names(self) -> Verdict | None:
        problem = reserved_name_problem(self.spec)
        return None if problem is None else Verdict(Outcome.ERROR, problem, rule_ids=("frama-c-name",))

    def _preprocess_with_clang(self) -> Verdict | None:
        for index, rel in enumerate(self.spec.sources.editable):
            argv = clang_trace_argv(self.ctx, rel, include_list_path(self.work, index))
            proc = self.invoke(f"clang-preprocess-{index}", "clang", argv, self.limits)
            if proc.error or proc.timed_out or proc.output_truncated or proc.exit_code != 0:
                return Verdict(Outcome.ERROR, f"clang -E of {rel} did not complete, so the files WP read cannot be compared")
            self.clang_texts[rel] = proc.stdout
        return None

    def _read_clang_code(self) -> Verdict | None:
        codes = {rel: without_macro_lines(without_directive_trace(text)) for rel, text in self.clang_texts.items()}
        self.code_gaps += words_read_differently(self, list(codes.values()))
        self.code_gaps += literals_rounded_twice(self, list(codes.values()))
        enums = read_types(self, codes)
        if isinstance(enums, ToolProblem):
            return Verdict(enums.outcome, enums.summary)
        if isinstance(enums, list):
            self.code_gaps += enums
            return None
        if all(unit.are_int_constants for unit in enums.values()) and not self._names_an_enum_type(codes):
            self.enum_types = INT_ENUM_TYPES
            self.enum_readings = {rel: unit.constant_readings for rel, unit in enums.items()}
            return None
        self.enum_readings = {rel: [*unit.constant_readings, *unit.type_readings] for rel, unit in enums.items()}
        self.code_gaps += enums_read_as_one(enums)
        for rel, unit in enums.items():
            gaps = misread_enum_constants(self, rel, unit, self.declarations[rel])
            if isinstance(gaps, ToolProblem):
                return Verdict(gaps.outcome, gaps.summary)
            self.code_gaps += gaps
        return None

    def _names_an_enum_type(self, codes: dict[str, str]) -> bool:
        sources = [(self.snapshot / rel).read_text(encoding="utf-8", errors="replace") for rel in codes]
        contracts = [annotation.body for text in (*self.headers.values(), *sources) for annotation in find_annotations(text)]
        macros = [macro for text in self.clang_texts.values() for macro in MACRO_DEFINITION_RE.findall(text)]
        return any(map(names_an_enum_type, (*codes.values(), *contracts, *macros)))

    def _read_clang_texts(self, run: FramaCRun) -> Verdict | None:
        files = frama_c_unit_files(self.ctx, run.text_dir)
        for index, (rel, by_clang) in enumerate(self.clang_texts.items()):
            unit = os.path.normpath(rel).replace(os.sep, "/")
            if unit not in files:
                return Verdict(Outcome.ERROR, f"no Frama-C or clang text of {rel} to compare, {ENTERED_FILES_CONSEQUENCE}")
            text, annotation_pass = kept_text(files[unit]), kept_annotation_pass(files[unit])
            problem = entered_files_problem(self.ctx, rel, by_clang, read_include_list(include_list_path(self.work, index)), text)
            if problem is not None:
                return Verdict(Outcome.ERROR, problem, rule_ids=(ENTERED_FILES_RULE_ID,))
            problem = annotation_pass_problem(rel, text, annotation_pass)
            if problem is not None:
                return Verdict(Outcome.ERROR, problem, rule_ids=("annotation-pass",))
            self.unit_texts.append(UnitTexts(rel, by_clang, text, annotation_pass))
            overridden = overridden_initializers(self, index, by_clang)
            if overridden is None:
                return Verdict(Outcome.ERROR, f"clang could not read its own preprocessed text of {rel}, {UNREAD_TEXT_CONSEQUENCE}")
            self.code_gaps += [*overridden, *misread_contracts(self, text, annotation_pass)]
        return None

    def _compare_with_clang(self, run: FramaCRun) -> Verdict | None:
        if self.compile_flags.not_applied:
            return None
        return disagreement_with_clang(run, self.unit_texts)

    def _prepare_run(self) -> Verdict | None:
        ctx = self.ctx
        wp = self.wp
        try:
            self.raw_root.mkdir(parents=True, exist_ok=True)
            (self.work / FRAMA_C_TEXT_DIR).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return Verdict(Outcome.ERROR, f"cannot prepare the Frama-C run: {exc}")
        problem = shell_unsafe_preprocessor_argument(ctx) or shell_unsafe_temp_dir(self.work / FRAMA_C_TEXT_DIR)
        if problem is not None:
            return Verdict(Outcome.ERROR, f"cannot prepare the Frama-C run: {problem}", rule_ids=("frama-c-shell-text",))
        self.limits = Limits(
            timeout_s=ctx.timeout(wp.timeout_s),
            memory_mb=wp.memory_mb,
            max_output_bytes=MAX_OUTPUT_BYTES,
            max_file_mb=MAX_FILE_MB,
        )
        self.details["prover_timeout_s"] = prover_timeout(ctx)
        self.details["prover_processes"] = prover_parallelism()
        flags, extra_checks = rte_flags(ctx)
        self.details["rte_checks"] = list(RTE_CLASSES) + [RTE_EXTRA_CHECK_DESCRIPTIONS[c] for c in extra_checks]
        self.details["rte_flags"] = flags
        self.mounts = ctx.mounts(extra_ro=extra_read_only_mounts(self.fc, wp.provers))
        self.env = {"PATH": tool_path(self.fc), "WHY3CONFIG": str(self.why3_conf), "TMPDIR": str(self.work / FRAMA_C_TEXT_DIR)}
        return None

    def _detect_why3_provers(self) -> Verdict | None:
        why3 = self.fc.why3
        if not why3:
            return Verdict(
                Outcome.ERROR,
                f"why3 was not found next to frama-c, so the provers' CPU time cannot be limited ({INSTALL_HINT})",
            )
        limits = Limits(timeout_s=min(WHY3_DETECT_TIMEOUT_S, self.limits.timeout_s))
        proc = self.invoke("why3-config", "why3", [why3, "config", "detect"], limits)
        if proc.timed_out or proc.error or proc.exit_code != 0 or not self.why3_conf.is_file():
            reason = proc.error or ("timed out" if proc.timed_out else f"exit {proc.exit_code}")
            return Verdict(
                Outcome.ERROR,
                f"`why3 config detect` failed ({reason}): "
                f"{redact((proc.stderr or proc.stdout).strip())[-MAX_WHY3_ERROR_TAIL:]}",
            )
        conf_text = self.why3_conf.read_text(encoding="utf-8", errors="replace")
        kept_conf = self.raw_root / "why3.conf"
        kept_conf.write_text(conf_text, encoding="utf-8")
        self.details["raw"]["why3_conf"] = self.ctx.relrun(kept_conf)
        self.details["provers_detected"] = why3_config_provers(conf_text)
        return None

    def _record_model_gaps(self, run: FramaCRun) -> None:
        warned = [gap for warning in run.console.warnings if (gap := warning_gap(warning))]
        self.model_gaps = list(dict.fromkeys([*warned, *self.code_gaps]))
        self.details[MODEL_GAPS_DETAIL] = gap_details(self, self.model_gaps)

    def _record_warning_facts(self, run: FramaCRun) -> None:
        facts = warning_facts(run.console.warnings)
        self.details["missing_specification"] = facts.missing_specification
        self.details["library_functions_with_generated_clauses"] = facts.generated_clauses
        self.details["other_warnings"] = facts.other

    def _report_failures(self, run: FramaCRun) -> ContractApplication:
        lines = SourceLines(self.snapshot)
        report_ref = run.report_ref
        tried = ", ".join(self.wp.provers)
        tally = run.tally
        self.failures += [refuted_goal_failure(entry, lines, report_ref) for entry in tally.invalid]
        self.failures += [
            unproved_goal_failure(entry, lines, report_ref, tried, self.details["prover_timeout_s"])
            for entry in tally.unproved
        ]
        self.failures += [smoke_test_failure(entry, lines, self.target, report_ref) for entry in tally.smoke_failed]
        self.failures += unreachable_code_failures(run.console.unreachable_places, lines, self.details["raw"]["wp_log"])
        if self.failures or self.model_gaps:
            self.diagnostics += missing_clause_diagnostics(run.console.messages)
        self.diagnostics += [failure_diagnostic(failure) for failure in self.failures]
        self._add_model_gap_failures(self.model_gaps)
        contract = contract_application(self.contracts, tally.target_goals)
        if not contract.applied:
            self.failures.append(
                contract_not_applied_failure(self.contracts, self.target, contract.missing_clause, report_ref)
            )
            self.diagnostics.append(failure_diagnostic(self.failures[-1], CONTRACT_NOT_APPLIED_RULE))
        return contract


def run_wp(ctx: BackendContext) -> StageResult:
    run = _WpRun(ctx)
    return run.result(run.decide())
