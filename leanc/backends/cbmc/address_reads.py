from __future__ import annotations

from leanc.backends.cbmc.argv import build_cbmc_argv
from leanc.backends.cbmc.block_size_search import for_at_most
from leanc.backends.cbmc.execution import STAGE, TOOL, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.output import PROPERTY_VIOLATED, interpret_output
from leanc.backends.cbmc.program_inputs import with_address_reads
from leanc.backends.cbmc.property_selection import SHOW_PROPERTIES_FLAG, property_list
from leanc.rules.address_reads import QUESTIONS

__all__ = ["paths_to_address_reads"]

SEARCH_S, MOST_QUESTIONS, SEARCH_LOG = 10.0, 16, "addresses read as numbers"


def _reads_an_address(entry: dict) -> bool:
    return entry.get("description") in QUESTIONS


def paths_to_address_reads(gate: CbmcGate) -> list[list[dict]]:
    ctx, limits = gate.ctx, for_at_most(gate.limits, SEARCH_S)

    def output_of(*options: str, selected: list[str]) -> str:
        argv = build_cbmc_argv(ctx, mode="vacuity", inputs=texts, selected=selected, smaller=gate.smaller_bounds)
        proc = ctx.run([*argv, *options], limits=limits, cwd=snapshot_cwd(ctx))
        gate.invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, SEARCH_LOG)))
        return proc.stdout

    if not gate.inputs.program.address_reads:
        return []
    texts = with_address_reads(ctx, gate.inputs)
    listed = property_list(output_of(SHOW_PROPERTIES_FLAG, selected=[]))
    reads = [] if isinstance(listed, str) else [entry["name"] for entry in listed if _reads_an_address(entry)][:MOST_QUESTIONS]
    results = interpret_output(output_of(selected=reads)).results if reads else None
    return [result["trace"] for result in results or [] if _reads_an_address(result) and result["status"] == PROPERTY_VIOLATED]
