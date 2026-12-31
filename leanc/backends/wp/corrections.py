from __future__ import annotations

import os
from pathlib import Path

from leanc.backends.wp.gate_state import WpGate
from leanc.backends.wp.verdict import Verdict
from leanc.foundation.redact import redacted_excerpt
from leanc.foundation.status import Outcome
from leanc.toolchain.context import leanc_wp_dir
from leanc.toolchain.framac import INSTALL_HINT

__all__ = ["compile_corrections", "corrections_module"]

CORRECTIONS_SOURCE = "leanc_corrections.ml"
FRAMA_C_WP_PACKAGE = "frama-c-wp.core"


def corrections_module(gate: WpGate) -> Path:
    return (gate.work / "corrections" / CORRECTIONS_SOURCE).with_suffix(".cmxs")


def compile_corrections(gate: WpGate) -> Verdict | None:
    module = corrections_module(gate)
    source = module.with_suffix(".ml")
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes((leanc_wp_dir() / CORRECTIONS_SOURCE).read_bytes())
    ocamlfind = os.path.join(gate.fc.bin_dir, "ocamlfind")
    argv = [ocamlfind, "ocamlopt", "-shared", "-package", FRAMA_C_WP_PACKAGE, "-o", module.name, source.name]
    proc = gate.invoke("corrections", "ocamlfind", argv, gate.limits, {"TMPDIR": str(source.parent)}, cwd=source.parent)
    if proc.ok:
        return None
    if proc.timed_out:
        return Verdict(Outcome.TIMEOUT, "ocamlfind did not compile Lean C's corrections of WP in time; no verdict")
    return Verdict(
        Outcome.ERROR,
        f"ocamlfind next to frama-c could not compile Lean C's corrections of WP ({proc.error or redacted_excerpt(proc.stderr)}); "
        f"without them WP proves wrong statements about shifts, large numbers and pointers to local variables ({INSTALL_HINT}); no verdict",
    )
