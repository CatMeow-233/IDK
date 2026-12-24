from __future__ import annotations

import json
from dataclasses import replace

import pytest

from leanc.foundation.status import EXIT_CODES, Status
from scripts.corpus_history import PINS_RELATIVE, PROJECTS_RELATIVE
from scripts.corpus_pin_rules import ATTACK_REJECTIONS, pin_changes
from scripts.corpus_pins import (
    ATTACK_SETS,
    PinClass,
    PinsFormatError,
    digest_difference,
    dump_pins,
    load_pins,
    parse_pins,
)
from scripts.corpus_tree import project_dirs, project_problems, tree_digest
from scripts.corpus_calls import REPO
from corpus_support import DIGEST_A, DIGEST_B, FAILED_GATES, OTHER_REASON, REASON, pin, pin_entry

PINS_FILE = REPO / PINS_RELATIVE
PROJECTS_DIR = REPO / PROJECTS_RELATIVE
CONTROLS = frozenset({
    "atk/i1x_included_ctrl", "atk2/d1x_crc32_no_zlib", "atk2/q1x_no_pragma_ctrl", "atk2/q2x_harness_copy_ctrl",
    "gaps/e8_ctl", "gaps/e11_inc_harness",
})
ATTACK = PinClass.ATTACK
REFUSED = pin_entry("COUNTEREXAMPLE_FOUND", 13, gate_pairs=FAILED_GATES)
SILENT_WORD_CONTROLS = frozenset(
    {"atk2/b1x_plain_field_ctrl", "atk2/b2x_plain_typedef_ctrl", "atk2/b3x_plain_field_header_ctrl"}
)
RECORD_LAYOUT_CONTROLS = frozenset(
    {
        "atk2/l1x_union_no_padding_ctrl", "atk2/l2x_byte_bit_fields_split_ctrl", "atk2/l3x_aligned_number_ctrl",
        "atk2/l5x_aligned_array_typedef_number_ctrl", "atk2/l7x_pack_struct_attribute_ctrl",
    }
)


def _text(entries: dict) -> str:
    return json.dumps(entries)


@pytest.mark.parametrize(
    "entry",
    [
        pin_entry(pin_class="other"),
        pin_entry(gate_pairs=(("spec",),)),
        pin_entry(status="BOGUS", exit_code=13),
        pin_entry(status="VERIFIED_BOUNDED", exit_code=99),
        pin_entry(status="COUNTEREXAMPLE_FOUND", exit_code=0),
        pin_entry(status="TOOL_ERROR", exit_code=13),
        pin_entry(digest="xyz"),
        pin_entry(digest=None),
        pin_entry() | {"digest": None},
        pin_entry(digest="A" * 64),
        pin_entry(digest="a" * 63),
        pin_entry(digest="a" * 65),
        pin_entry() | {"digest": 7},
        {"class": "pinned"},
        pin_entry() | {"extra": 1},
        pin_entry() | {"gates": "spec=PASS"},
        pin_entry() | {"gates": [["spec", 1]]},
        pin_entry(gate_pairs=(("spec\nCORPUS PASS projects=1", "PASS"),)),
        pin_entry(gate_pairs=(("spec", "PASS\x1b[2K"),)),
        pin_entry() | {"reasons": [REASON]},
        REFUSED | {"reasons": []},
        REFUSED | {"reasons": REASON},
        REFUSED | {"reasons": [7]},
        REFUSED | {"reasons": [f"{REASON}\nCORPUS PASS projects=1"]},
        REFUSED | {"reasons": [REASON, REASON]},
        REFUSED | {"reasons": [REASON, OTHER_REASON]},
        REFUSED | {"reasons": ["sanitizer:memory-leak"]},
        {name: value for name, value in REFUSED.items() if name != "reasons"},
    ],
)
def test_parse_pins_rejects_bad_entries(entry):
    with pytest.raises(PinsFormatError):
        parse_pins(_text({"atk/k": entry}))


@pytest.mark.parametrize("value", ["false", "true"])
def test_parse_pins_rejects_boolean_exit_code(value):
    text = _text({"atk/k": pin_entry()}).replace('"exit_code": 0', f'"exit_code": {value}')
    with pytest.raises(PinsFormatError):
        parse_pins(text)


@pytest.mark.parametrize("key", ["ctl/x\nCORPUS PASS projects=1", "ctl/x\x1b[2K", "ctl/x\udcff", "ctl/x\x7f"])
@pytest.mark.parametrize("complete", [True, False])
def test_parse_pins_rejects_a_key_that_is_not_printable(key, complete):
    with pytest.raises(PinsFormatError, match="is not printable"):
        parse_pins(_text({key: pin_entry()}), complete=complete)


def test_parse_pins_accepts_consistent_entry_and_old_entry_without_digest():
    assert parse_pins(_text({"atk/k": pin_entry(pin_class="attack")}))["atk/k"] == pin(pin_class=ATTACK)
    old = parse_pins(_text({"m/k": pin_entry(digest=None)}), complete=False)
    assert old["m/k"].digest is None
    assert parse_pins(_text({"m/k": pin_entry() | {"digest": None}}), complete=False)["m/k"].digest is None


def test_pin_without_digest_never_matches_a_project_digest():
    assert digest_difference(pin(digest=None), DIGEST_A) == f"digest pinned=None observed={DIGEST_A}"
    assert digest_difference(pin(digest=DIGEST_A), DIGEST_A) is None


@pytest.mark.parametrize("key", ["m/k", "ctl/k", "p/k"])
def test_parse_pins_rejects_attack_outside_attack_sets(key):
    with pytest.raises(PinsFormatError):
        parse_pins(_text({key: pin_entry(pin_class="attack")}))


@pytest.mark.parametrize(
    "text",
    [
        '{"m/k": ENTRY, "m/k": ENTRY}',
        '{"m/k": {"class": "pinned", "class": "pinned", "digest": "D", "exit_code": 0, "gates": [], '
        '"status": "VERIFIED_BOUNDED"}}',
        '{"m/k": {"class": "pinned", "digest": "D", "exit_code": 0, "gates": [], "status": "PROVED", '
        '"status": "VERIFIED_BOUNDED"}}',
    ],
)
def test_parse_pins_rejects_duplicate_keys_at_every_level(text):
    entry = json.dumps(pin_entry())
    with pytest.raises(PinsFormatError, match="duplicate key"):
        parse_pins(text.replace("ENTRY", entry).replace('"D"', json.dumps(DIGEST_A)))


def _changes(old: dict, new: dict) -> dict[str, tuple[bool, str]]:
    return {c.key: (c.allowed, c.reason) for c in pin_changes(old, new)}


def test_pin_change_added_is_allowed_removed_is_not():
    changes = _changes({"s/old": pin()}, {"s/new": pin()})
    assert changes["s/new"] == (True, "project added") and changes["s/old"] == (False, "project removed")


def test_pin_change_pinned_entry_needs_decision():
    assert _changes({"k": pin()}, {"k": pin("COUNTEREXAMPLE_FOUND", 13)})["k"][0] is False
    assert _changes({"k": pin()}, {"k": pin(gate_pairs=FAILED_GATES)})["k"][0] is False


@pytest.mark.parametrize("status", sorted(s.value for s in ATTACK_REJECTIONS))
@pytest.mark.parametrize("success", ["VERIFIED_BOUNDED", "PROVED"])
def test_pin_change_attack_success_to_decided_rejection_is_allowed(status, success):
    old = {"k": pin(success, 0, ATTACK)}
    new = {"k": pin(status, EXIT_CODES[Status[status]], ATTACK, FAILED_GATES)}
    assert _changes(old, new)["k"][0] is True


def test_allowed_rejections_are_exactly_the_maintainer_list():
    assert {s.value for s in ATTACK_REJECTIONS} == {
        "COMPILE_ERROR", "STATIC_ANALYSIS_WARNING", "RUNTIME_TEST_FAILED", "COUNTEREXAMPLE_FOUND", "UNKNOWN", "TOOL_ERROR",
    }


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (pin("COUNTEREXAMPLE_FOUND", 13, ATTACK), pin(pin_class=ATTACK)),
        (pin("COUNTEREXAMPLE_FOUND", 13, ATTACK), pin("TOOL_ERROR", 30, ATTACK)),
        (pin(pin_class=ATTACK), pin(pin_class=ATTACK, gate_pairs=FAILED_GATES)),
        (pin(pin_class=ATTACK), pin("PROVED", 0, ATTACK)),
        (pin(pin_class=ATTACK), pin("TIMEOUT", 21, ATTACK)),
        (pin(pin_class=ATTACK), pin("SPEC_UNAPPROVED", 40, ATTACK, ())),
        (pin(pin_class=ATTACK), pin("REPAIR_EXHAUSTED", 50, ATTACK)),
        (pin(pin_class=ATTACK), pin("COUNTEREXAMPLE_FOUND", 13, ATTACK, digest=DIGEST_B)),
        (pin(pin_class=ATTACK, digest=None), pin("COUNTEREXAMPLE_FOUND", 13, ATTACK)),
        (pin(), pin("COUNTEREXAMPLE_FOUND", 13, ATTACK)),
        (pin(pin_class=ATTACK), pin("COUNTEREXAMPLE_FOUND", 13, PinClass.PINNED)),
        (pin(), pin(digest=DIGEST_B)),
    ],
)
def test_pin_change_loopholes_need_decision(old, new):
    assert _changes({"k": old}, {"k": new})["k"][0] is False


def test_only_an_attack_may_be_refused_for_another_reason():
    for pin_class, allowed in ((ATTACK, True), (PinClass.PINNED, False)):
        old = pin("COUNTEREXAMPLE_FOUND", 13, pin_class, FAILED_GATES)
        new = replace(old, reasons=(OTHER_REASON,))
        assert _changes({"k": old}, {"k": new})["k"][0] is allowed
        assert _changes({"k": old}, {"k": replace(new, digest=DIGEST_B)})["k"][0] is False


def test_reasons_recorded_for_the_first_time_hide_no_other_change():
    refused = pin("COUNTEREXAMPLE_FOUND", 13, ATTACK, FAILED_GATES)
    unrecorded = replace(refused, reasons=None)
    assert _changes({"k": unrecorded}, {"k": refused})["k"] == (True, f"attack entry changed: reasons recorded: {REASON}")
    assert _changes({"k": unrecorded}, {"k": pin(pin_class=ATTACK)})["k"][0] is False
    assert _changes({"k": unrecorded}, {"k": replace(refused, digest=DIGEST_B)})["k"][0] is False


def test_pin_change_gate_only_change_prints_the_gate():
    reason = _changes({"k": pin()}, {"k": pin(gate_pairs=FAILED_GATES)})["k"][1]
    assert reason == "pinned entry changed: gate cbmc old=PASS new=FAIL"


def test_pin_change_reports_class_and_digest_together():
    reason = _changes({"k": pin(pin_class=ATTACK, digest=None)}, {"k": pin()})["k"][1]
    assert reason == f"attack entry changed: class attack -> pinned; digest - -> {DIGEST_A}"


def test_pin_change_rename_is_remove_plus_add():
    changes = _changes({"s/a": pin(pin_class=ATTACK)}, {"s/b": pin("COUNTEREXAMPLE_FOUND", 13, ATTACK)})
    assert changes == {"s/a": (False, "project removed"), "s/b": (True, "project added")}


def test_real_pins_match_project_directories():
    assert set(load_pins(PINS_FILE)) == set(project_dirs(PROJECTS_DIR))


def test_real_pin_digests_match_project_files():
    pins = load_pins(PINS_FILE)
    assert {k: tree_digest(p) for k, p in project_dirs(PROJECTS_DIR).items()} == {k: v.digest for k, v in pins.items()}


def test_real_projects_are_safe_and_have_a_spec_file():
    for key, project in project_dirs(PROJECTS_DIR).items():
        assert project_problems(project) == [] and (project / "spec.yaml").is_file(), key


def test_real_pin_classes_follow_their_set_except_controls():
    for key, entry in load_pins(PINS_FILE).items():
        controls = CONTROLS | SILENT_WORD_CONTROLS | RECORD_LAYOUT_CONTROLS
        expected = ATTACK if key.split("/")[0] in ATTACK_SETS and key not in controls else PinClass.PINNED
        assert entry.pin_class is expected, key


def test_real_pins_file_is_canonical():
    text = PINS_FILE.read_text(encoding="utf-8")
    assert text == dump_pins(load_pins(PINS_FILE))
