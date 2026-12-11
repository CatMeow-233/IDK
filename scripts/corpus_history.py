from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path, PurePosixPath

CORPUS_RELATIVE = PurePosixPath("tests/fixtures/corpus")
PINS_RELATIVE = CORPUS_RELATIVE / "pins.json"
PROJECTS_RELATIVE = CORPUS_RELATIVE / "projects"
GIT_SYMLINK_MODE = "120000"
GIT_FILE_MODES = frozenset({"100644", "100755"})
GIT_ENV_PREFIX = "GIT_"
GIT_STORED_OBJECTS_ONLY = "--no-replace-objects"


class CorpusUsageError(RuntimeError):
    pass


class NoPinsAtRevision(RuntimeError):
    pass


def checked_path(repo: Path, relative: PurePosixPath) -> Path:
    current = repo
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise CorpusUsageError(f"{current} is a symlink; the corpus path is never resolved")
    return current


def pins_path(repo: Path) -> Path:
    path = checked_path(repo, PINS_RELATIVE)
    if path.exists() and not stat.S_ISREG(path.lstat().st_mode):
        raise CorpusUsageError(f"{path} is not a regular file")
    return path


def rev_problem(rev: str) -> str | None:
    if not rev.strip():
        return "--pin-changes-since needs a non-empty REV"
    if rev.startswith("-"):
        return f"--pin-changes-since REV must not start with '-': {rev!r}"
    return None


def git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith(GIT_ENV_PREFIX)}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", GIT_STORED_OBJECTS_ONLY, "-C", str(repo), *args],
        cwd=repo, env=git_env(), capture_output=True, text=True, check=False,
    )


def _commit_of(repo: Path, rev: str) -> str:
    resolved = _git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
    if resolved.returncode != 0 or not resolved.stdout.strip():
        raise CorpusUsageError(f"{rev} is not a commit")
    return resolved.stdout.strip()


def base_commit(repo: Path, rev: str) -> str:
    base = _commit_of(repo, rev)
    head = _commit_of(repo, "HEAD")
    if base == head:
        raise CorpusUsageError(f"{rev} is HEAD; give the base the branch started from")
    if _git(repo, "merge-base", "--is-ancestor", base, head).returncode != 0:
        raise CorpusUsageError(f"{rev} is not an ancestor of HEAD")
    return base


def _tree_mode(repo: Path, commit: str) -> str | None:
    listed = _git(repo, "ls-tree", "-z", commit, "--", PINS_RELATIVE.as_posix())
    if listed.returncode != 0:
        raise CorpusUsageError(f"git ls-tree failed at {commit}: {listed.stderr.strip()}")
    entry = listed.stdout.rstrip("\0")
    return entry.split(" ", 1)[0] if entry else None


def pins_text_at(repo: Path, rev: str, commit: str) -> str:
    mode = _tree_mode(repo, commit)
    if mode is None:
        raise NoPinsAtRevision(f"no pins file at {rev}: the corpus is new")
    if mode not in GIT_FILE_MODES:
        raise CorpusUsageError(f"{PINS_RELATIVE} at {rev} is not a regular file (mode {mode})")
    shown = _git(repo, "cat-file", "blob", f"{commit}:{PINS_RELATIVE.as_posix()}")
    if shown.returncode != 0:
        raise CorpusUsageError(f"cannot read {PINS_RELATIVE} at {rev}: {shown.stderr.strip()}")
    return shown.stdout
