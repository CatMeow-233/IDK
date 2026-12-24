from __future__ import annotations

from leanc.rules.clang_nodes import REFERENCE, nodes
from leanc.rules.clang_tree import RefusedCode, source_offset

__all__ = ["DIRECT_ALLOCATION", "refuse_direct_allocations"]

DIRECT_ALLOCATOR = "__CPROVER_allocate"
DIRECT_ALLOCATION = (
    f"{DIRECT_ALLOCATOR} is used: CBMC can make a block of another size than the call asks for, and miss a write behind it; "
    "call malloc() or calloc(), which Lean C answers with its own models"
)


def refuse_direct_allocations(root: dict) -> None:
    for node in nodes(root):
        if node["kind"] == REFERENCE and node["referencedDecl"].get("name") == DIRECT_ALLOCATOR:
            raise RefusedCode(DIRECT_ALLOCATION, source_offset(node))
