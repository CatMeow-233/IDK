from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from cbmc_replay_support import write_executable
from cprover_support import MEASURED_CBMC_VERSION, release_line
from record_layout_support import layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.gate_state import UNMEASURED_RELEASE_RULE_ID, CbmcGate
from leanc.backends.wp.assumptions import wp_assumptions
from leanc.backends.wp.build_target import UNQUERIED_BUILD_TARGET
from leanc.backends.wp.compile_flags import classify_wp_compile_flags
from leanc.foundation.status import Outcome
from leanc.pipeline import doctor
from leanc.specs.model import WPConfig
from leanc.toolchain.cprover import TESTED_BOUNDED_CBMC, unmeasured_bounded_release
from leanc.toolchain.framac import TESTED_FRAMAC, unmeasured_framac_release

MEASURED_FRAMAC_VERSION = "33.0 (Arsenic)"
OTHER_FRAMAC_VERSION = "29.0 (Copper)"
OTHER_CBMC_VERSION = release_line("cbmc", "6.4.1")
CBMC_CASES = [(MEASURED_CBMC_VERSION, False), (OTHER_CBMC_VERSION, True), (None, True)]


def test_every_cbmc_version_but_the_measured_release_gets_a_text():
    assert TESTED_BOUNDED_CBMC == ("5.95.1",)
    assert unmeasured_bounded_release(MEASURED_CBMC_VERSION) is None
    for version in (OTHER_CBMC_VERSION, "5.95.1", "5.95.1 (cbmc-5.95.1) (cbmc-6.4.1)"):
        text = unmeasured_bounded_release(version)
        assert text.startswith(f"CBMC {version}: the bounded cbmc gate was measured on release 5.95.1 only")
    assert unmeasured_bounded_release(None).startswith("CBMC (unknown version): ")


def test_every_frama_c_version_but_the_measured_release_gets_a_text():
    assert TESTED_FRAMAC == ("33.0",)
    assert unmeasured_framac_release(MEASURED_FRAMAC_VERSION) is None
    for version in (OTHER_FRAMAC_VERSION, "33.1 (Arsenic)", "33.0-beta (Arsenic)"):
        text = unmeasured_framac_release(version)
        assert text.startswith(f"Frama-C {version}: the wp gate was measured on release 33.0 only")
    assert unmeasured_framac_release(None).startswith("Frama-C (unknown version): ")


@pytest.mark.parametrize("version, warned", CBMC_CASES)
def test_the_cbmc_gate_reports_another_release_without_changing_its_outcome(tmp_path, version, warned):
    ctx = layout_project(tmp_path, source=tally_source(""))
    ctx.tools = dataclasses.replace(ctx.tools, cbmc="/opt/cbmc/bin/cbmc", cbmc_version=version)
    result = CbmcGate.start(ctx).finish(Outcome.PASS, "passed")
    text = unmeasured_bounded_release(version)
    reported = [(item.rule_id, item.severity, item.message) for item in result.diagnostics]
    assert result.outcome is Outcome.PASS
    assert reported == ([(UNMEASURED_RELEASE_RULE_ID, "warning", text)] if warned else [])
    assert (text in result.details["assumptions"]) is warned


def test_a_missing_cbmc_is_not_called_an_unmeasured_release(tmp_path):
    ctx = layout_project(tmp_path, source=tally_source(""))
    ctx.tools = dataclasses.replace(ctx.tools, cbmc=None, cbmc_version=None)
    assert run_cbmc(ctx).diagnostics == []


@pytest.mark.parametrize("version, named", [(MEASURED_FRAMAC_VERSION, False), (OTHER_FRAMAC_VERSION, True)])
def test_a_wp_proof_with_another_frama_c_release_says_so(tmp_path, version, named):
    ctx = layout_project(tmp_path, source=tally_source(""))
    ctx.spec.wp = WPConfig()
    flags = classify_wp_compile_flags([], UNQUERIED_BUILD_TARGET)
    listing = {"problem": None, "project": [], "frama_c_headers": [], "imported_modules": [], "inline_assembly": []}
    witness = {"requires_clauses": 0, "problem": None, "cases": []}
    details = {
        "frama_c_version": version, "prover_versions": {}, "assumed_properties": listing, "other_warnings": [],
        "precondition_witness": witness, "contract_replay": {"problem": "no sandbox", "calls": 0},
    }
    statements = wp_assumptions(ctx, details, flags, Outcome.PASS, Outcome.PASS)
    assert (unmeasured_framac_release(version) in statements) is named


def test_the_doctor_rows_warn_about_other_releases_and_stay_ok(tmp_path, monkeypatch):
    cbmc = write_executable(
        tmp_path / "cbmc", f"[ \"$1\" = --version ] && echo '{OTHER_CBMC_VERSION}' || echo '\"cProverStatus\": \"success\"'"
    )
    frama_c = write_executable(tmp_path / "frama-c", f"echo '{OTHER_FRAMAC_VERSION}'")
    monkeypatch.setattr(doctor, "find_framac", lambda: SimpleNamespace(frama_c=frama_c, why3="/x/why3"))
    for row, text in (
        (doctor._cbmc_check(cbmc, tmp_path), unmeasured_bounded_release(OTHER_CBMC_VERSION)),
        (doctor._framac_check(), unmeasured_framac_release(OTHER_FRAMAC_VERSION)),
    ):
        assert row.ok and row.fix == "" and row.detail.endswith(f"; warning: {text}")
