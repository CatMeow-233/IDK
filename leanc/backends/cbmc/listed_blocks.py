from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from leanc.backends.cbmc.output import PROPERTY_HOLDS

__all__ = [
    "LONGEST_LISTED_BLOCK",
    "NOTED_SIZE_PROPERTIES",
    "OTHER_SIZE_CHECK",
    "BlockSizes",
    "FoundSizes",
    "beside_the_listed_sizes",
    "hides_zeros",
    "realloc_by_size",
    "sizes_that_occur",
    "with_blocks_by_size",
    "without_hidden_zeros",
]

BlockSizes = Mapping[str, tuple[int, ...]]


@dataclass(frozen=True)
class FoundSizes:
    sizes: BlockSizes
    most_blocks: int

    def describe(self) -> str:
        return "; ".join(f"{name}: {', '.join(map(str, self.sizes[name]))}" for name in sorted(self.sizes))


LONGEST_LISTED_BLOCK, NO_SIZE = 125, -1
CLEARED = {"malloc": 0, "realloc": 0, "calloc": 1}
KNOWN_SIZES, LISTED_SIZES = "leanc_known_sizes", "leanc_listed_sizes"
LISTED_REALLOC, MOVING_ALLOCATOR = "leanc_listed_realloc", "realloc"
OTHER_SIZE_FUNCTION = "leanc_library_other_size"
OTHER_SIZE_CHECK = "leanc_model: every block has a size that the model lists"
BLOCK_OF_ANY_SIZE, BLOCK_BY_SIZE = "__CPROVER_allocate(leanc_library_block_size(", "leanc_library_block_by_size(("
ZEROS_HIDDEN = "    __VERIFIER_hide_the_zeros(allocated);\n"
NOTED_SIZES = "leanc_library_sizes_of_"
SIZES_AND_MORE = LONGEST_LISTED_BLOCK + 2
NOTED_SIZE_PROPERTIES = tuple(f"{NOTED_SIZES}{name}.assertion.{number + 1}" for name in CLEARED for number in range(SIZES_AND_MORE))
NOTED_SIZE_RE = re.compile(rf"^\[{NOTED_SIZES}(?P<name>\w+)\.assertion\.(?P<number>\d+)\] .*: (?P<status>SUCCESS|FAILURE)$", re.M)
CONDITIONS_RE = re.compile(r"^Generated (?P<count>\d+) VCC\(s\)", re.M)
CHOSEN_BY_SIZE = """#line 1 "<builtin-library-leanc_block_by_size>"
enum {{ leanc_size_of_a_block_of_any_size = {any_size} }};
{helpers}static void *leanc_library_block_by_size(__CPROVER_size_t size, __CPROVER_bool cleared)
{{
__CPROVER_HIDE:;
    if (leanc_library_symex_knows(size)) {{
        return leanc_library_filled(__CPROVER_allocate(leanc_library_block_size(size), cleared));
    }}
    if (cleared) {{
{calloc}    }} else if (leanc_library_realloc != leanc_no_realloc) {{
{realloc}    }} else {{
{malloc}    }}
    return {otherwise};
}}

"""
BLOCK_OF_A_LISTED_SIZE = "        if (size == {size}) {{ return leanc_library_filled(__CPROVER_allocate({object}, {cleared})); }}\n"
UNION_OF_BYTES = "union leanc_bytes_of_{size} {{ union {{ char bytes[{size}]; }}; }};\n"
POINTER_BYTES = 8
LONG_BLOCK = f"leanc_library_filled(__CPROVER_allocate({LONGEST_LISTED_BLOCK}, cleared))"


def _noted(name: str) -> str:
    conditions = "".join(f'    __CPROVER_assert(size != {size}, "{size}");\n' for size in range(LONGEST_LISTED_BLOCK + 1))
    longer = f'    __CPROVER_assert(size <= {LONGEST_LISTED_BLOCK}, "longer");\n'
    return f"static void {NOTED_SIZES}{name}(__CPROVER_size_t size)\n{{\n__CPROVER_HIDE:;\n{conditions}{longer}}}\n\n"


def _in_a_union(size: int, hold_pointers: bool) -> bool:
    return hold_pointers and size > 0 and size % POINTER_BYTES == 0


def _listed(sizes: BlockSizes, name: str, hold_pointers: bool) -> str:
    objects = {size: f"sizeof(union leanc_bytes_of_{size})" if _in_a_union(size, hold_pointers) else str(size) for size in sizes.get(name, ())}
    return "".join(BLOCK_OF_A_LISTED_SIZE.format(size=size, object=text, cleared=CLEARED[name]) for size, text in objects.items())


def _noting_the_sizes() -> str:
    helpers = "".join(map(_noted, CLEARED))
    return CHOSEN_BY_SIZE.format(any_size=LONGEST_LISTED_BLOCK, helpers=helpers, otherwise=LONG_BLOCK, **{name: f"        {NOTED_SIZES}{name}(size);\n" for name in CLEARED})


def _choosing_by_size(sizes: BlockSizes, hold_pointers: bool) -> str:
    in_unions = sorted({size for listed in sizes.values() for size in listed if _in_a_union(size, hold_pointers)})
    unions = "".join(UNION_OF_BYTES.format(size=size) for size in in_unions)
    otherwise = f"{OTHER_SIZE_FUNCTION}(), (void *)0"
    return CHOSEN_BY_SIZE.format(any_size=NO_SIZE, helpers=unions, otherwise=otherwise, **{name: _listed(sizes, name, hold_pointers) for name in CLEARED})


def realloc_by_size(sections: Mapping[str, str]) -> str:
    return sections[LISTED_REALLOC].replace(LISTED_REALLOC, MOVING_ALLOCATOR)


def hides_zeros(models: str) -> bool:
    return ZEROS_HIDDEN in models


def without_hidden_zeros(models: str) -> str:
    return models.replace(ZEROS_HIDDEN, "")


def with_blocks_by_size(models: str, sections: Mapping[str, str], sizes: BlockSizes | None, *, hold_pointers: bool = False) -> str:
    chosen = _noting_the_sizes() if sizes is None else _choosing_by_size(sizes, hold_pointers)
    by_size = without_hidden_zeros(models).replace(BLOCK_OF_ANY_SIZE, BLOCK_BY_SIZE)
    return sections[KNOWN_SIZES] + sections[LISTED_SIZES] + chosen + by_size


def sizes_that_occur(stdout: str) -> FoundSizes | None:
    noted, conditions = list(NOTED_SIZE_RE.finditer(stdout)), CONDITIONS_RE.search(stdout)
    occur: dict[str, list[int]] = defaultdict(list)
    for item in noted:
        if item["status"] != PROPERTY_HOLDS:
            occur[item["name"]].append(int(item["number"]) - 1)
    sizes = {name: tuple(sorted(found)) for name, found in occur.items()}
    if len(noted) != len(NOTED_SIZE_PROPERTIES) or conditions is None or not sizes or max(map(max, sizes.values())) > LONGEST_LISTED_BLOCK:
        return None
    return FoundSizes(sizes, int(conditions["count"]) // SIZES_AND_MORE * max(map(len, sizes.values())))


def beside_the_listed_sizes(results: list[dict]) -> list[dict] | None:
    checks = [result for result in results if str(result.get("property")).partition(".")[0] == OTHER_SIZE_FUNCTION]
    if [(check.get("description"), check.get("status")) for check in checks] != [(OTHER_SIZE_CHECK, PROPERTY_HOLDS)]:
        return None
    return [result for result in results if result not in checks]
