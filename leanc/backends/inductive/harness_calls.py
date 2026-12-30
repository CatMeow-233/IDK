from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from leanc.backends.inductive.harness_loops import HarnessLoops, loops_of_the_harness
from leanc.backends.inductive.harness_narrowing import Span, main_exit_problems, pre_call_write_problems
from leanc.rules.c_names import TERMINATION_NAMES
from leanc.rules.harness_assumptions import AssumeSite, assume_sites
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.loop_fronts import BEHIND_A_LOOP, IN_FRONT_OF_A_LOOP
from leanc.rules.preprocessor import Origin, linemarker
from leanc.rules.unit_view import Body, Reference, Scope, UnitView, unclassified_reference

__all__ = [
    "ASSUME_AFTER_CLAIMED_CALL_LABEL",
    "HARNESS_PATH_ENDING_NAMES",
    "CLAIMED_CALLS_COUNTER",
    "CLAIMED_ENTERED_FLAG",
    "EDITABLE_ENTERED_FLAG",
    "HARNESS_FLAGS",
    "CLAIMED_CALL_LABEL_PREFIX",
    "ENTRY_POINT",
    "FREE_ANCHOR_CALL",
    "FREE_DECLARATION",
    "RETURN_PROBE_PREFIX",
    "CallSite",
    "HarnessLayout",
    "ReturnKind",
    "claimed_call_label",
    "harness_layout",
    "instrumented_harness",
    "reserved_identifier_problems",
    "return_probe_label",
    "body_references",
]

CLAIMED_CALLS_COUNTER = "leanc_claimed_calls"
CLAIMED_ENTERED_FLAG = "leanc_claimed_entered"
EDITABLE_ENTERED_FLAG = "leanc_editable_entered"
HARNESS_FLAGS = (CLAIMED_CALLS_COUNTER, CLAIMED_ENTERED_FLAG, EDITABLE_ENTERED_FLAG)
CLAIMED_CALL_LABEL_PREFIX = "leanc_claimed_call:"
ASSUME_AFTER_CLAIMED_CALL_LABEL = "leanc_assume_after_claimed_call"
RETURN_PROBE_PREFIX = "leanc_return:"
RETURNED_VALUE = "leanc_returned"
ASSUMED_VALUE = "leanc_assumed"
FREE_FUNCTION = "free"
FREE_DECLARATION = f"void {FREE_FUNCTION}(void *);"
FREE_ANCHOR_CALL = f"{FREE_FUNCTION}((void *)0);"
ENTRY_POINT = "main"
NO_PARAMETERS = ("", "void")
MAIN_WITH_PARAMETERS = (
    f"{ENTRY_POINT}() of the inductive harness takes parameters, which goto-instrument 5.95.1 cannot give it; write `int {ENTRY_POINT}(void)`"
)
LINEMARKER_ESCAPES = {"\\": "\\\\", '"': '\\"'}
_RESERVED_IDENTIFIER_RE = re.compile(r"(?<![\w$])(leanc_)\w*", re.IGNORECASE)
_RESERVED_IN_EDITABLE_CODE_RE = re.compile(rf"(?<![\w$])(leanc_|{INSERTED_PREFIX})\w*", re.IGNORECASE)
_TAG_KEYWORD_RE = re.compile(r"(?<![\w$])(?:struct|union|enum)\s*$")
_SIZE_OF_A_CONDITION_RE = re.compile(r"(?<![\w$])sizeof\s*\(\s*\(")
_AS_A_TRUTH_VALUE_RE = re.compile(r"\)\s*\?\s*1\s*:\s*0\s*\)")
TAG_LOOKBEHIND_CHARS = 32
ERROR_EXIT_NAMES = frozenset({"err", "errx", "verr", "verrx"})
HARNESS_PATH_ENDING_NAMES = TERMINATION_NAMES | ERROR_EXIT_NAMES


class ReturnKind(str, Enum):
    VALUE = "value"
    VOID = "void"


@dataclass(frozen=True)
class CallSite:
    function: str
    start: int
    close: int
    origin: Origin | None

    @property
    def where(self) -> str:
        return f"{self.origin.file}:{self.origin.line}" if self.origin else "?"


@dataclass(frozen=True)
class _Wrap:
    prefix_at: int
    prefix: str
    suffix_at: int
    suffix: str

    @property
    def span(self) -> int:
        return self.suffix_at - self.prefix_at


@dataclass(frozen=True)
class HarnessLayout:
    calls: tuple[CallSite, ...] = ()
    assumes: tuple[AssumeSite, ...] = ()
    main_body_open: int | None = None
    problems: tuple[str, ...] = ()
    loops: HarnessLoops = HarnessLoops()


def body_references(pp: str, name: str) -> list[str]:
    view = UnitView(pp)
    return [
        view.where(reference.start)
        for reference in view.references([name])
        if view.context_of(reference.start) in (Scope.BODY, Scope.UNKNOWN_BLOCK)
    ]


def _main_problems(view: UnitView, harness: str) -> tuple[int | None, list[str]]:
    mains = [site for site in view.sites if site.name == ENTRY_POINT]
    if len(mains) != 1:
        return None, [f"the harness translation unit defines {ENTRY_POINT}() {len(mains)} times; it must define it once"]
    origin = view.origin(mains[0].offset)
    if origin is None or origin.file != harness:
        return None, [f"{ENTRY_POINT}() is defined at {view.where(mains[0].offset)}, not in the harness {harness}"]
    end_of_the_name = mains[0].offset + len(ENTRY_POINT)
    opening, closing = view.call_open(end_of_the_name), view.call_close(end_of_the_name)
    if opening is not None and view.code[opening + 1 : closing].strip() not in NO_PARAMETERS:
        return None, [f"{view.where(opening)}: {MAIN_WITH_PARAMETERS}"]
    return mains[0].body_open, []


def _entry_point_problems(view: UnitView) -> list[str]:
    problems = []
    for reference in view.references([ENTRY_POINT]):
        scope = view.context_of(reference.start)
        if scope is Scope.BODY:
            problems.append(
                f"{view.where(reference.start)}: {ENTRY_POINT} is referenced inside a function body; calling "
                f"{ENTRY_POINT}() again would restart the claimed-call count"
            )
        elif scope is Scope.UNKNOWN_BLOCK:
            problems.append(unclassified_reference(view, reference))
    return problems


def _conditions_only_measured(view: UnitView) -> list[Span]:
    opened = [size.end() - 1 for size in _SIZE_OF_A_CONDITION_RE.finditer(view.code)]
    conditions = [Span(opening, view.pairs[opening]) for opening in opened if opening in view.pairs]
    return [condition for condition in conditions if _AS_A_TRUTH_VALUE_RE.match(view.code, condition.close)]


def _call_sites(view: UnitView, claimed: Sequence[str]) -> tuple[list[CallSite], list[str]]:
    never_run = _conditions_only_measured(view)
    calls: list[CallSite] = []
    problems: list[str] = []
    for reference in view.references(claimed):
        scope = view.context_of(reference.start)
        close = view.call_close(reference.end)
        if scope is Scope.BODY and close is not None:
            if any(condition.open < reference.start < condition.close for condition in never_run):
                continue
            calls.append(CallSite(reference.name, reference.start, close, view.origin(reference.start)))
        elif scope is Scope.UNKNOWN_BLOCK:
            problems.append(unclassified_reference(view, reference))
        elif close is None and scope is not Scope.RECORD:
            problems.append(
                f"{view.where(reference.start)}: claimed function {reference.name} is used other than in a direct call "
                "(address taken, function pointer or shadowing name); claimed calls must be direct calls"
            )
    return calls, problems


def _calls_inside_assumes(view: UnitView, calls: list[CallSite], assumes: list[AssumeSite]) -> list[str]:
    return [
        f"{view.where(call.start)}: claimed function {call.function} is called inside {assume.spelling} at "
        f"{view.where(assume.start)}; an assumption must not depend on a claimed call"
        for assume in assumes
        for call in calls
        if assume.open < call.start < assume.close
    ]


def _assume_order_problems(view: UnitView, calls: list[CallSite], assumes: list[AssumeSite]) -> list[str]:
    first_call: dict[Body | None, CallSite] = {}
    for call in sorted(calls, key=lambda site: site.start):
        first_call.setdefault(view.body_of(call.start), call)
    problems = []
    for assume in assumes:
        first = first_call.get(view.body_of(assume.start))
        if first is not None and assume.start > first.start:
            problems.append(
                f"{view.where(assume.start)}: {assume.spelling} after the call of the claimed function {first.function} "
                f"at {first.where} in the same function; every harness assumption must come before the first "
                "claimed call"
            )
    return problems


def _reserved_identifier_problems(view: UnitView, reserved: re.Pattern[str] = _RESERVED_IDENTIFIER_RE) -> list[str]:
    return [
        f"{view.where(match.start())}: {match.group()} uses the {match[1].lower()} prefix reserved for the inserted checks"
        for match in reserved.finditer(view.code)
    ]


def reserved_identifier_problems(pp: str) -> list[str]:
    return _reserved_identifier_problems(UnitView(pp), _RESERVED_IN_EDITABLE_CODE_RE)


def _is_tag(view: UnitView, offset: int) -> bool:
    return _TAG_KEYWORD_RE.search(view.code, max(0, offset - TAG_LOOKBEHIND_CHARS), offset) is not None


def _may_end_paths(view: UnitView, reference: Reference) -> bool:
    scope = view.context_of(reference.start)
    if scope in (Scope.BODY, Scope.UNKNOWN_BLOCK):
        return True
    return scope is Scope.FILE and view.call_open(reference.end) is None and not _is_tag(view, reference.start)


def _termination_problems(view: UnitView) -> list[str]:
    return [
        f"{view.where(reference.start)}: {reference.name} ends the path or jumps out of it without a check; CBMC "
        "prunes such a path like an assumption, so the inductive harness and the code it includes must not use it "
        "(not even as a function pointer value)"
        for reference in view.references(sorted(HARNESS_PATH_ENDING_NAMES))
        if _may_end_paths(view, reference)
    ]


def _main_span(view: UnitView, main_body_open: int | None) -> Span | None:
    if main_body_open is None or main_body_open not in view.pairs:
        return None
    return Span(main_body_open, view.pairs[main_body_open])


def _in_main(view: UnitView, main: Span, offset: int) -> bool:
    body = view.body_of(offset)
    return body is not None and body.open == main.open


def _narrowing_problems(view: UnitView, main: Span | None, calls: list[CallSite], assumes: list[AssumeSite]) -> list[str]:
    if main is None:
        return []
    problems = main_exit_problems(view.code, view.pairs, main, view.where)
    main_calls = [call for call in calls if _in_main(view, main, call.start)]
    if not main_calls:
        return problems
    first = min(main_calls, key=lambda call: call.start)
    earlier = [assume.close for assume in assumes if _in_main(view, main, assume.start) and assume.close < first.start]
    window = Span(max(earlier, default=main.open) + 1, first.close + 1)
    writes = pre_call_write_problems(view.code, view.pairs, main, window, first.function, first.where, view.where)
    return problems + writes


def _uncalled_problems(calls: list[CallSite], claimed: Sequence[str]) -> list[str]:
    called = {call.function for call in calls}
    return [f"claimed function {name} is never called from the harness" for name in claimed if name not in called]


def _first_line_problems(pp: str) -> list[str]:
    if linemarker(pp.partition("\n")[0]) is not None:
        return []
    return ["the preprocessed harness does not start with a linemarker, so injected lines would shift its line numbers"]


def harness_layout(pp: str, claimed: Sequence[str], harness: str, *, as_written: bool = True) -> HarnessLayout:
    view = UnitView(pp)
    main_body_open, problems = _main_problems(view, harness)
    problems = _first_line_problems(pp) + problems
    problems += _entry_point_problems(view) + _reserved_identifier_problems(view) + _termination_problems(view)
    calls, call_problems = _call_sites(view, claimed)
    assumes, assume_problems = assume_sites(view)
    problems += call_problems + assume_problems
    problems += _calls_inside_assumes(view, calls, assumes) + _assume_order_problems(view, calls, assumes)
    problems += _narrowing_problems(view, _main_span(view, main_body_open), calls, assumes) if as_written else []
    problems += _uncalled_problems(calls, claimed)
    return HarnessLayout(tuple(calls), tuple(assumes), main_body_open, tuple(problems), loops_of_the_harness(view, harness))


def claimed_call_label(function: str) -> str:
    return f"{CLAIMED_CALL_LABEL_PREFIX}{function}"


def return_probe_label(function: str) -> str:
    return f"{RETURN_PROBE_PREFIX}{function}"


def _assertion(condition: str, label: str) -> str:
    return f'__CPROVER_assert({condition}, "{label}")'


def _claimed_call_prefix(function: str) -> str:
    check = _assertion(f"{CLAIMED_CALLS_COUNTER} == 0", claimed_call_label(function))
    return f"({check}, {CLAIMED_CALLS_COUNTER} = 1, "


def _call_wrap(call: CallSite, returns: Mapping[str, ReturnKind] | None) -> _Wrap:
    prefix = _claimed_call_prefix(call.function)
    suffix = ")"
    if returns is not None:
        probe = _assertion("0", return_probe_label(call.function))
        if returns[call.function] is ReturnKind.VOID:
            suffix = f", {probe})"
        else:
            prefix += f"({{ __auto_type {RETURNED_VALUE} = "
            suffix = f"; {probe}; {RETURNED_VALUE}; }}))"
    return _Wrap(call.start, prefix, call.close + 1, suffix)


def _assume_wrap(assume: AssumeSite) -> _Wrap:
    check = _assertion(f"{CLAIMED_CALLS_COUNTER} == 0", ASSUME_AFTER_CLAIMED_CALL_LABEL)
    return _Wrap(assume.open + 1, f"({{ _Bool {ASSUMED_VALUE} = (", assume.close, f"); {check}; {ASSUMED_VALUE}; }})")


def _in_front(offset: int, text: str, end: int) -> _Wrap:
    return _Wrap(offset, text, end, "")


def _resets() -> str:
    return "".join(f" {flag} = 0;" for flag in HARNESS_FLAGS) + f" {FREE_ANCHOR_CALL} "


def _insertions(pp: str, layout: HarnessLayout, returns: Mapping[str, ReturnKind] | None) -> dict[int, list[str]]:
    if layout.main_body_open is None:
        raise ValueError("the harness layout has no main() body")
    wraps = [
        *(_in_front(offset, text, len(pp) + 1) for offset, text in ((layout.main_body_open + 1, _resets()), *layout.loops.starts)),
        *(_Wrap(start, IN_FRONT_OF_A_LOOP, end, BEHIND_A_LOOP) for start, end in layout.loops.spans),
        *(_call_wrap(call, returns) for call in layout.calls),
        *(_assume_wrap(assume) for assume in layout.assumes),
    ]
    keyed: dict[int, list[tuple[tuple[int, int], str]]] = {}
    for wrap in wraps:
        keyed.setdefault(wrap.prefix_at, []).append(((1, -wrap.span), wrap.prefix))
        if wrap.suffix:
            keyed.setdefault(wrap.suffix_at, []).append(((0, wrap.span), wrap.suffix))
    return {offset: [text for _, text in sorted(pieces, key=lambda piece: piece[0])] for offset, pieces in keyed.items()}


def _linemarker(harness: str) -> str:
    escaped = "".join(LINEMARKER_ESCAPES.get(char, char) for char in harness)
    return f'# 1 "{escaped}"'


def instrumented_harness(
    pp: str, layout: HarnessLayout, harness: str, returns: Mapping[str, ReturnKind] | None = None
) -> str:
    if layout.problems:
        raise ValueError("the harness layout has problems")
    pieces = _insertions(pp, layout, returns)
    out: list[str] = []
    end = len(pp)
    for offset in sorted(pieces, reverse=True):
        out += [pp[offset:end], "".join(pieces[offset])]
        end = offset
    out.append(pp[:end])
    body = "".join(reversed(out))
    return f"{_linemarker(harness)}\nint {', '.join(HARNESS_FLAGS)};\n{FREE_DECLARATION}\n{body}"
