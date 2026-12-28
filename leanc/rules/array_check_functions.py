from __future__ import annotations

from collections.abc import Collection

__all__ = [
    "ARRAY_BEHIND", "ARRAY_CHECK_FUNCTIONS", "ARRAY_GIVEN", "ARRAY_STORED", "ARRAY_TAKEN", "BYTES_BETWEEN", "BYTES_FIT", "CHOSEN_BYTES_FIT",
    "CHOSEN_FITS", "CHOSEN_TEXT_FITS", "COMPARED_BYTES", "ELEMENT_FITS", "ENDS_IF", "IS_LOST", "LENIENT", "NOTES_FOR_THE_CHECKS", "PART_ROOM", "PLACE_TYPE",
    "POINTERS_SEEN_EVERYWHERE", "POINTER_MOVED", "POINTER_TAKEN", "PRINTED_FITS", "ROWS_FIT", "ROW_AT", "SEARCH_FITS", "SIZE_TYPE", "START_AND_SIZE", "STRICT",
    "TAKEN_PLACE", "TAKEN_SIZE", "TAKEN_START", "TEXT_FITS", "prototypes",
]

PLACE_TYPE, SIZE_TYPE, TRUTH_TYPE, VOID = "const char *", "unsigned long", "_Bool", "void"
START_AND_SIZE = (PLACE_TYPE, SIZE_TYPE)


def _functions(*names: str) -> tuple[str, ...]:
    return tuple(f"__VERIFIER_{name}" for name in names)


BYTES_FIT, ROWS_FIT, TEXT_FITS, SEARCH_FITS, PRINTED_FITS, ELEMENT_FITS = _functions(
    "bytes_fit", "rows_fit", "text_fits", "search_fits", "printed_fits", "element_fits"
)
COMPARED_BYTES, BYTES_BETWEEN, ARRAY_BEHIND, ROW_AT = _functions("compared_bytes", "bytes_between", "array_behind", "row_at")
ARRAY_GIVEN, ARRAY_TAKEN, POINTER_TAKEN, TAKEN_START, TAKEN_SIZE, TAKEN_PLACE = _functions(
    "array_given", "array_taken", "pointer_taken", "taken_start", "taken_size", "taken_place"
)
ARRAY_STORED, POINTER_MOVED, POINTERS_SEEN_EVERYWHERE, IS_LOST = _functions("array_stored", "pointer_moved", "pointers_seen_everywhere", "is_lost")
CHOSEN_FITS, CHOSEN_BYTES_FIT, CHOSEN_TEXT_FITS, PART_ROOM = _functions("chosen_fits", "chosen_bytes_fit", "chosen_text_fits", "part_room")
[ENDS_IF] = _functions("ends_if")
NOTES_FOR_THE_CHECKS = (ARRAY_GIVEN, ARRAY_STORED, POINTER_MOVED, POINTERS_SEEN_EVERYWHERE)
LENIENT, STRICT = "0", "2"
_PROTOTYPES = {
    BYTES_FIT: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE),
    ROWS_FIT: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, *START_AND_SIZE, SIZE_TYPE),
    TEXT_FITS: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE),
    SEARCH_FITS: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, PLACE_TYPE),
    PRINTED_FITS: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE, SIZE_TYPE),
    COMPARED_BYTES: (SIZE_TYPE, TRUTH_TYPE, SIZE_TYPE),
    BYTES_BETWEEN: (SIZE_TYPE, PLACE_TYPE, PLACE_TYPE),
    ARRAY_BEHIND: (PLACE_TYPE, PLACE_TYPE, PLACE_TYPE, TRUTH_TYPE),
    ELEMENT_FITS: (TRUTH_TYPE, PLACE_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE),
    ROW_AT: (PLACE_TYPE, PLACE_TYPE, *START_AND_SIZE, *START_AND_SIZE),
    ARRAY_GIVEN: (VOID, SIZE_TYPE, SIZE_TYPE, *START_AND_SIZE, *START_AND_SIZE),
    ARRAY_TAKEN: (VOID, SIZE_TYPE, SIZE_TYPE, PLACE_TYPE),
    POINTER_TAKEN: (VOID, SIZE_TYPE, SIZE_TYPE, PLACE_TYPE),
    TAKEN_START: (PLACE_TYPE, TRUTH_TYPE),
    TAKEN_SIZE: (SIZE_TYPE, TRUTH_TYPE),
    TAKEN_PLACE: (PLACE_TYPE, VOID),
    ARRAY_STORED: (VOID, PLACE_TYPE, *START_AND_SIZE, *START_AND_SIZE, SIZE_TYPE),
    POINTER_MOVED: (VOID, PLACE_TYPE, *START_AND_SIZE),
    POINTERS_SEEN_EVERYWHERE: (VOID, VOID),
    IS_LOST: (TRUTH_TYPE, SIZE_TYPE),
    CHOSEN_FITS: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE, SIZE_TYPE),
    CHOSEN_BYTES_FIT: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE),
    CHOSEN_TEXT_FITS: (TRUTH_TYPE, PLACE_TYPE, *START_AND_SIZE, SIZE_TYPE, SIZE_TYPE, *START_AND_SIZE),
    ENDS_IF: (VOID, TRUTH_TYPE),
    PART_ROOM: (SIZE_TYPE, *START_AND_SIZE, *START_AND_SIZE, *START_AND_SIZE, SIZE_TYPE, SIZE_TYPE, TRUTH_TYPE),
}
_CALLED_BY_THESE = _functions(
    "room", "ends_among_eight", "is_in_one_object", "place_in", "may_be_behind", "is_the_only_end", "is_behind", "chosen_room", "pointer_seen", "is_the_chosen_row", "chosen_stored", "row_stored",
    "is_the_first_member",
)
ARRAY_CHECK_FUNCTIONS = (*_PROTOTYPES, *_CALLED_BY_THESE)


def prototypes(called: Collection[str]) -> str:
    return "".join(f"{result} {name}({', '.join(given)}); " for name, (result, *given) in _PROTOTYPES.items() if name in called)
