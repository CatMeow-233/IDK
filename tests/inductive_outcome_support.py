from __future__ import annotations

import json

from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data

from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import run_inductive


def inductive_outcome(
    tmp_path, source: str, contract: dict, in_the_harness: str = "", files: dict[str, str] | None = None, before_the_harness: str = ""
):
    tmp_path.mkdir(exist_ok=True)
    path = tmp_path / "tally.c"
    path.write_text(source, encoding="utf-8")
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8").replace("{\n", f"{{\n{in_the_harness}", 1)
    harness = harness.replace("int main", f"{before_the_harness}int main", 1)
    data, extra = tally_spec_data(("tally_below",)), {INDUCTIVE_HARNESS: harness, **(files or {})}
    data["sources"]["editable"] += [name for name in extra if name.startswith("src/")]
    ctx = tally_context(tmp_path, data=data, source=path, contracts=json.dumps({"loops": [contract]}), extra=extra)
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    return run_inductive(ctx)
