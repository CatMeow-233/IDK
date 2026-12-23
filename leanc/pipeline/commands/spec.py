from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from leanc.backends.approved_programs import approved_program_definitions
from leanc.backends.cbmc.flag_effects import static_flag_refusal
from leanc.foundation.errors import LeanCError
from leanc.foundation.status import Status, exit_code
from leanc.foundation.text import visible_controls
from leanc.foundation.workspace import Workspace
from leanc.pipeline.commands.console import Console, setup_logging
from leanc.pipeline.commands.session import (
    explicit_root,
    make_provider,
    new_run,
    spec_and_root,
)
from leanc.pipeline.generation import DRAFT_ORIGIN, draft_spec
from leanc.rules.editable_definitions import EditableDefinitions, definitions_json, definitions_lines
from leanc.specs.approval import (
    approve_spec,
    approved_snapshot,
    check_approval,
    protected_file_hashes,
)
from leanc.specs.loader import (
    diff_spec_dicts,
    load_spec,
    spec_canonical_dict,
    spec_hash,
    spec_to_yaml,
)
from leanc.specs.model import Spec
from leanc.toolchain.context import VerifyOptions

APPROVAL_CONFIRMATION = "approve"
SHOWN_SPEC_CHANGES = 50
SHOWN_HASH_CHARS = 16
WARNING_HEAD = "leanc: WARNING: "
AI_DRAFT_APPROVAL_WARNING = (
    f"{WARNING_HEAD}this spec is an AI DRAFT (provenance.origin: ai-draft). Approving makes it, its harness "
    "and its tests the trusted verification standard."
)
APPROVING_HEADING = "Approving spec"
REVIEW_HEADING = "Review only (nothing is approved): spec"
YES_SKIPPED_REVIEW = (
    "--yes skipped the review screen; `leanc spec review SPEC` shows it, including the names the approved programs "
    "take from the editable code"
)


def _read_requirement(args) -> str:
    if args.requirement_file:
        try:
            return Path(args.requirement_file).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise LeanCError(f"cannot read --requirement-file: {exc}") from None
        except UnicodeDecodeError as exc:
            raise LeanCError(f"--requirement-file is not valid UTF-8 (byte offset {exc.start})") from None
    if args.requirement:
        return args.requirement
    raise LeanCError("give --requirement TEXT or --requirement-file FILE")


def cmd_spec_draft(args) -> int:
    console = Console(args.json)
    root = explicit_root(args) or Path(".").resolve()
    requirement = _read_requirement(args)
    _, run_dir = new_run(root, "draft-")
    setup_logging(run_dir / "leanc.log", args.verbose)
    provider = make_provider(args, root, run_dir)
    written = draft_spec(requirement, args.id, root, provider, title=args.title, force=args.force)
    console.emit(
        {"status": Status.SPEC_UNAPPROVED.value, "trusted": False, "written": written, "provider": provider.info.model_dump()}
    )
    console.info("wrote an UNTRUSTED spec draft (it has no effect until approved):")
    for kind, rel in written.items():
        if kind != "validation":
            console.info(f"  {kind:<8} {root / rel}")
    console.info(f"schema validation: {written.get('validation')}")
    if not provider.info.real_llm:
        console.info("note: produced by the mock provider (fixed fixtures), not by a real LLM")
    return exit_code(Status.SPEC_UNAPPROVED)


def _tell_reviewer(message: str, **print_options) -> None:
    print(visible_controls(message), file=sys.stderr, **print_options)


def _warn_of_refused_flags(spec: Spec) -> None:
    refusal = static_flag_refusal(spec)
    if refusal is not None:
        _tell_reviewer(f"{WARNING_HEAD}{refusal}")


def _changes_since_approval(spec: Spec, root: Path) -> list[str] | None:
    previous = approved_snapshot(root, spec.spec_id)
    return diff_spec_dicts(previous, spec_canonical_dict(spec)) if previous else None


def _review_lines(heading: str, spec: Spec, root: Path, files: dict[str, str], definitions: EditableDefinitions) -> list[str]:
    lines = [f"{heading} {spec.spec_id} v{spec.version} (sha256 {spec_hash(spec)})"]
    changes = _changes_since_approval(spec, root)
    if changes is not None:
        lines.append("changes since the last approved version:" if changes else "no field changes since last approval")
        lines.extend("  " + change for change in changes[:SHOWN_SPEC_CHANGES])
    lines.append("protected files (these become trusted and hash-locked):")
    lines.extend(f"  {path}  {digest[:SHOWN_HASH_CHARS]}" for path, digest in files.items())
    lines.extend(definitions_lines(definitions))
    return lines


def _definitions(spec: Spec, root: Path, files: dict[str, str], announce: Callable[[str], None] | None) -> EditableDefinitions:
    return approved_program_definitions(spec, root, files, VerifyOptions(), announce=announce)


def _show_review(spec: Spec, root: Path, files: dict[str, str]) -> None:
    definitions = _definitions(spec, root, files, _tell_reviewer)
    for line in _review_lines(APPROVING_HEADING, spec, root, files, definitions):
        _tell_reviewer(line)


def _reviewer_confirms() -> bool:
    _tell_reviewer(f"type '{APPROVAL_CONFIRMATION}' to confirm: ", end="", flush=True)
    return input().strip() == APPROVAL_CONFIRMATION


def cmd_spec_approve(args) -> int:
    console = Console(args.json)
    spec_path, root = spec_and_root(args)
    spec = load_spec(spec_path)
    ws = Workspace(root)
    rel = ws.relpath(spec_path)
    files = protected_file_hashes(spec, ws)
    if spec.provenance.origin == DRAFT_ORIGIN:
        _tell_reviewer(AI_DRAFT_APPROVAL_WARNING)
    _warn_of_refused_flags(spec)
    if not args.yes:
        if not sys.stdin.isatty():
            raise LeanCError("refusing to approve non-interactively; review the spec and pass --yes")
        _show_review(spec, root, files)
        if not _reviewer_confirms():
            console.err("not approved")
            return exit_code(Status.SPEC_UNAPPROVED)
    record = approve_spec(spec, rel, ws, approved_by=args.by, note=args.note or "")
    console.emit({k: v for k, v in record.items() if k != "spec_snapshot"})
    console.info(
        f"approved {spec.spec_id} v{spec.version} by {record['approved_by']} "
        f"(sha256 {record['spec_hash'][:SHOWN_HASH_CHARS]}...)"
    )
    for path, digest in files.items():
        console.info(f"  locked {path}  {digest[:SHOWN_HASH_CHARS]}")
    if args.yes:
        console.info(YES_SKIPPED_REVIEW)
    return 0


def cmd_spec_review(args) -> int:
    console = Console(args.json)
    spec_path, root = spec_and_root(args)
    spec = load_spec(spec_path)
    files = protected_file_hashes(spec, Workspace(root))
    _warn_of_refused_flags(spec)
    definitions = _definitions(spec, root, files, None if args.json else console.err)
    console.emit(
        {
            "spec_id": spec.spec_id,
            "version": spec.version,
            "spec_hash": spec_hash(spec),
            "changes_since_approval": _changes_since_approval(spec, root),
            "protected_files": files,
            "editable_definitions": definitions_json(definitions),
        }
    )
    for line in _review_lines(REVIEW_HEADING, spec, root, files, definitions):
        console.info(line)
    return exit_code(Status.TOOL_ERROR) if definitions.missing_programs else 0


def cmd_spec_status(args) -> int:
    console = Console(args.json)
    spec_path, root = spec_and_root(args)
    spec = load_spec(spec_path)
    check = check_approval(spec, Workspace(root))
    previous = approved_snapshot(root, spec.spec_id)
    changes = diff_spec_dicts(previous, spec_canonical_dict(spec)) if previous else []
    console.emit({**check.model_dump(mode="json"), "changes_since_approval": changes, "origin": spec.provenance.origin})
    console.info(f"spec {spec.spec_id} v{spec.version}  origin={spec.provenance.origin}")
    console.info(f"status: {'APPROVED' if check.approved else 'SPEC_UNAPPROVED'}")
    if check.approved:
        console.info(f"approved by {check.approved_by} at {check.approved_at}")
    for reason in check.reasons:
        console.info(f"  - {reason}")
    for change in changes[:SHOWN_SPEC_CHANGES]:
        console.info(f"  {change}")
    return 0 if check.approved else exit_code(Status.SPEC_UNAPPROVED)


def cmd_spec_show(args) -> int:
    console = Console(args.json)
    spec = load_spec(args.spec)
    console.emit({"spec_hash": spec_hash(spec), "spec": spec_canonical_dict(spec), "protected_files": spec.protected_paths()})
    console.info(f"# sha256 {spec_hash(spec)}")
    console.info(f"# protected files: {', '.join(spec.protected_paths())}")
    if spec.verification is not None:
        console.info(f"# effective CBMC checks: {', '.join(spec.effective_cbmc_checks())}")
    console.info(f"# gates: {', '.join(spec.gates)} (+ mandatory integrity gate after compile)")
    console.info(spec_to_yaml(spec))
    return 0
