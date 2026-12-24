from __future__ import annotations

import json
import os
from dataclasses import replace

import pytest

from scripts.corpus import main
from scripts.corpus_pins import Observation, PinClass, load_pins
from corpus_support import (
    DIGEST_B,
    FAILED_GATES,
    OTHER_REASON,
    REASON,
    FakePipeline,
    gates,
    make_projects,
    pin,
    pin_entry,
    pins_file,
    pins_for,
    project_digest,
    projects_root,
    reasons_for,
    run_main,
    write_pins,
    write_raw_pins,
)

KEYS = ["a/one", "b/two"]


@pytest.fixture
def repo(tmp_path):
    make_projects(tmp_path, KEYS)
    write_pins(tmp_path, pins_for(tmp_path, KEYS))
    return tmp_path


def _observe(key: str, status: str = "VERIFIED_BOUNDED", exit_code: int = 0, gate_pairs=None) -> Observation:
    return Observation(key, exit_code, status, gates(*(gate_pairs or ())), reasons_for(status))


def test_equal_results_pass(repo, capsys):
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 0 and lines == ["CORPUS PASS projects=2"]
    assert sorted(pipeline.calls) == KEYS


@pytest.mark.parametrize(
    ("observation", "expected"),
    [
        (_observe("a/one", "COUNTEREXAMPLE_FOUND", 13, FAILED_GATES), "a/one: exit_code pinned=0 observed=13"),
        (_observe("a/one", "PROVED", 0), "a/one: status pinned=VERIFIED_BOUNDED observed=PROVED"),
        (_observe("a/one", gate_pairs=FAILED_GATES), "a/one: gate cbmc pinned=PASS observed=FAIL"),
        (_observe("a/one", gate_pairs=(("spec", "PASS"), ("compile", "PASS"))), "a/one: gates pinned="),
        (Observation("a/one", error="timeout after 900s"), "a/one: timeout after 900s"),
        (Observation("a/one", error="crash exit_code=70"), "a/one: crash exit_code=70"),
        (Observation("a/one", error="unparsable verify output exit_code=0"), "a/one: unparsable verify output"),
    ],
)
def test_each_difference_fails(repo, capsys, observation, expected):
    code, lines = run_main(repo, [], FakePipeline({"a/one": observation}), capsys)
    assert code == 1
    assert any(line.startswith(expected) for line in lines[:-1])
    assert lines[-1].startswith("CORPUS FAIL differences=") and lines[-1].endswith("projects=2")


def test_another_reason_for_the_same_refusal_is_a_difference(repo, capsys):
    refused = {"status": "COUNTEREXAMPLE_FOUND", "exit_code": 13, "gate_pairs": FAILED_GATES}
    write_pins(repo, pins_for(repo, KEYS, **refused))
    by_another_rule = replace(_observe("a/one", *("COUNTEREXAMPLE_FOUND", 13, FAILED_GATES)), reasons=(OTHER_REASON,))
    pipeline = FakePipeline({"a/one": by_another_rule}, pin("COUNTEREXAMPLE_FOUND", 13, gate_pairs=FAILED_GATES))
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 1 and lines == [
        f"a/one: reason {REASON} only pinned", f"a/one: reason {OTHER_REASON} only observed", "CORPUS FAIL differences=2 projects=2"
    ]


def test_project_without_pin_fails(tmp_path, capsys):
    make_projects(tmp_path, KEYS)
    write_pins(tmp_path, pins_for(tmp_path, ["a/one"]))
    code, lines = run_main(tmp_path, [], FakePipeline(), capsys)
    assert code == 1 and lines == ["b/two: project without a pin", "CORPUS FAIL differences=1 projects=2"]


def test_pin_without_project_fails(repo, capsys):
    write_pins(repo, pins_for(repo, KEYS) | {"c/gone": pin_entry()})
    code, lines = run_main(repo, [], FakePipeline(), capsys)
    assert code == 1 and lines == ["c/gone: pin without a project", "CORPUS FAIL differences=1 projects=2"]


def test_partial_run_without_difference_exits_3(repo, capsys):
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--only", "a/*"], pipeline, capsys)
    assert code == 3 and pipeline.calls == ["a/one"]
    assert lines == ["CORPUS PARTIAL differences=0 projects=1 only=a/*"]


def test_partial_run_with_difference_exits_1(repo, capsys):
    pipeline = FakePipeline({"a/one": Observation("a/one", error="timeout after 900s")})
    code, lines = run_main(repo, ["--only", "a/*", "--only", "b/*"], pipeline, capsys)
    assert code == 1 and lines[-1] == "CORPUS PARTIAL differences=1 projects=2 only=a/*,b/*"


def test_partial_json_run_exits_3(repo, capsys):
    code, lines = run_main(repo, ["--only", "a/*", "--json"], FakePipeline(), capsys)
    assert code == 3 and json.loads("\n".join(lines))["summary"].startswith("CORPUS PARTIAL differences=0")


@pytest.mark.parametrize("globs", [["z/*"], ["a/*", "nomatch/*"]])
def test_glob_matching_no_project_is_usage_error(repo, capsys, globs):
    pipeline = FakePipeline()
    code, lines = run_main(repo, [arg for g in globs for arg in ("--only", g)], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert globs[-1] in pipeline.stderr


def test_environment_problem_is_exit_2(repo, capsys):
    code = main([], runner=FakePipeline(), check_environment=lambda work: "leanc resolves elsewhere", repo=repo)
    assert code == 2 and "CORPUS" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [
        ["--pin-changes-since", "HEAD", "--only", "a/*"],
        ["--pin-changes-since", "HEAD", "--write-pins"],
        ["--pin-changes-since", ""],
        ["--pin-changes-since", " "],
        ["--pin-changes-since=-x"],
        ["--pin-changes-since=--all"],
    ],
)
def test_usage_problems_are_exit_2_and_run_nothing(repo, capsys, argv):
    pipeline = FakePipeline()
    code, lines = run_main(repo, argv, pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []


def test_missing_pins_file_is_exit_2(tmp_path, capsys):
    make_projects(tmp_path, KEYS)
    code, _ = run_main(tmp_path, [], FakePipeline(), capsys)
    assert code == 2


def test_malformed_pins_file_is_exit_2(tmp_path, capsys):
    make_projects(tmp_path, KEYS)
    write_raw_pins(tmp_path, json.dumps({"a/one": {"class": "pinned"}}))
    code, _ = run_main(tmp_path, [], FakePipeline(), capsys)
    assert code == 2


def test_symlinked_pins_file_is_refused(repo, capsys):
    real = repo / "real.json"
    pins_file(repo).rename(real)
    pins_file(repo).symlink_to(real)
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert "pins.json is a symlink" in pipeline.stderr


def test_symlinked_corpus_parent_directory_is_refused(repo, capsys):
    corpus = pins_file(repo).parent
    corpus.rename(repo / "real_corpus")
    corpus.symlink_to(repo / "real_corpus")
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert "corpus is a symlink" in pipeline.stderr


def test_json_output_carries_summary(repo, capsys):
    code, lines = run_main(repo, ["--json"], FakePipeline(), capsys)
    payload = json.loads("\n".join(lines))
    assert code == 0 and payload["summary"] == "CORPUS PASS projects=2" and set(payload["observations"]) == set(KEYS)


def test_changed_project_content_is_a_difference_and_not_run(repo, capsys):
    pinned = project_digest(repo, "a/one")
    (projects_root(repo) / "a/one/spec.yaml").write_text("leanc_spec: 2\n", encoding="utf-8")
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    observed = project_digest(repo, "a/one")
    assert code == 1 and pipeline.calls == ["b/two"]
    assert lines == [f"a/one: digest pinned={pinned} observed={observed}: project files changed, not run",
                     "CORPUS FAIL differences=1 projects=2"]


def test_added_project_file_changes_the_digest(repo):
    before = project_digest(repo, "a/one")
    (projects_root(repo) / "a/one/extra.c").write_text("", encoding="utf-8")
    assert project_digest(repo, "a/one") != before


def test_write_pins_records_digest_keeps_class_and_adds_new_as_pinned(tmp_path, capsys):
    make_projects(tmp_path, KEYS + ["atk/x"])
    write_pins(tmp_path, {"atk/x": pin_entry(pin_class="attack", digest=DIGEST_B), "c/gone": pin_entry()})
    pipeline = FakePipeline({"atk/x": _observe("atk/x", "COUNTEREXAMPLE_FOUND", 13, FAILED_GATES)})
    code, lines = run_main(tmp_path, ["--write-pins"], pipeline, capsys)
    written = load_pins(pins_file(tmp_path))
    assert code == 0 and lines[-1] == "CORPUS PINS WRITTEN changed=4 projects=3"
    assert lines[:-1] == [
        "pin written: a/one: project added",
        f"pin written: atk/x: attack entry changed: digest {DIGEST_B} -> {project_digest(tmp_path, 'atk/x')}; "
        "status VERIFIED_BOUNDED -> COUNTEREXAMPLE_FOUND; gate cbmc old=PASS new=FAIL; reason cbmc:assertion only new",
        "pin written: b/two: project added",
        "pin written: c/gone: project removed",
    ]
    assert set(written) == set(KEYS + ["atk/x"]) and "atk/x" in pipeline.calls
    expected = pin("COUNTEREXAMPLE_FOUND", 13, PinClass.ATTACK, FAILED_GATES, project_digest(tmp_path, "atk/x"))
    assert written["atk/x"] == expected
    assert written["b/two"].pin_class is PinClass.PINNED and written["b/two"].digest == project_digest(tmp_path, "b/two")


def test_write_pins_with_only_merges(repo, capsys):
    before = load_pins(pins_file(repo))
    pipeline = FakePipeline({"a/one": _observe("a/one", "PROVED", 0)})
    code, _ = run_main(repo, ["--write-pins", "--only", "a/*"], pipeline, capsys)
    written = load_pins(pins_file(repo))
    assert code == 0 and written["b/two"] == before["b/two"] and written["a/one"].status == "PROVED"


def test_write_pins_gives_reasons_to_pins_that_a_merge_left_without(repo, capsys):
    refused = {"status": "COUNTEREXAMPLE_FOUND", "exit_code": 13, "gate_pairs": FAILED_GATES}
    old = {key: {name: value for name, value in entry.items() if name != "reasons"} for key, entry in pins_for(repo, KEYS, **refused).items()}
    write_raw_pins(repo, json.dumps(old))
    pipeline = FakePipeline(default=pin("COUNTEREXAMPLE_FOUND", 13, gate_pairs=FAILED_GATES))
    assert run_main(repo, [], pipeline, capsys)[0] == 2 and pipeline.calls == []
    code, lines = run_main(repo, ["--write-pins", "--only", "b/*"], pipeline, capsys)
    assert code == 1 and lines[1:] == [
        "still incomplete: a/one: reasons is not a non-empty list of printable strings", "CORPUS PINS WRITTEN changed=1 projects=1 incomplete=1"
    ]
    code, lines = run_main(repo, ["--write-pins"], pipeline, capsys)
    assert code == 0 and lines[0] == f"pin written: a/one: pinned entry changed: reasons recorded: {REASON}"
    assert {entry.reasons for entry in load_pins(pins_file(repo)).values()} == {(REASON,)}


def test_write_pins_refuses_projects_without_result(repo, capsys):
    before = pins_file(repo).read_text(encoding="utf-8")
    pipeline = FakePipeline({"a/one": Observation("a/one", error="timeout after 900s")})
    code, lines = run_main(repo, ["--write-pins"], pipeline, capsys)
    assert code == 1 and pins_file(repo).read_text(encoding="utf-8") == before
    assert lines[-2:] == ["pins not written: 1 project(s) without a result, 0 invalid entries",
                          "CORPUS FAIL differences=1 projects=2"]


def _add_python_file(project):
    (project / "src").mkdir()
    (project / "src" / "json.py").write_text("", encoding="utf-8")


def _add_leanc_dir(project):
    (project / "leanc").mkdir()
    (project / "leanc" / "data.txt").write_text("", encoding="utf-8")


def _add_leanc_file(project):
    (project / "leanc").write_text("", encoding="utf-8")


def _add_symlink(project):
    (project / "link.c").symlink_to("/etc/hostname")


def _add_fifo(project):
    os.mkfifo(project / "pipe")


@pytest.mark.parametrize(
    ("plant", "problem"),
    [
        (_add_python_file, "python file src/json.py"),
        (_add_leanc_dir, "top-level entry leanc"),
        (_add_leanc_file, "top-level entry leanc"),
        (_add_symlink, "symlink link.c"),
        (_add_fifo, "special file pipe"),
    ],
)
def test_unsafe_project_is_refused_before_running(repo, capsys, plant, problem):
    plant(projects_root(repo) / "b/two")
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--only", "a/*"], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert f"b/two: {problem}" in pipeline.stderr


@pytest.mark.parametrize("level", ["set", "project"])
def test_symlinked_corpus_directory_is_refused(tmp_path, capsys, level):
    make_projects(tmp_path, ["a/one"])
    outside = tmp_path / "outside" / "two"
    outside.mkdir(parents=True)
    (outside / "spec.yaml").write_text("x\n", encoding="utf-8")
    link = projects_root(tmp_path) / ("c" if level == "set" else "a/two")
    link.symlink_to(outside.parent if level == "set" else outside)
    write_pins(tmp_path, pins_for(tmp_path, ["a/one"]))
    pipeline = FakePipeline()
    code, _ = run_main(tmp_path, [], pipeline, capsys)
    assert code == 2 and pipeline.calls == []


def _indented(text: str) -> str:
    return json.dumps(json.loads(text), indent=4) + "\n"


@pytest.mark.parametrize(
    "respell",
    [_indented, lambda text: "\n" + text, lambda text: " " + text, lambda text: text + "\n", lambda text: text + " "],
)
def test_non_canonical_pins_file_is_exit_2(repo, capsys, respell):
    canonical = pins_file(repo).read_text(encoding="utf-8")
    pins_file(repo).write_text(respell(canonical), encoding="utf-8")
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert "not in canonical form" in pipeline.stderr


def test_write_pins_names_each_digest_change(repo, capsys):
    pinned = project_digest(repo, "a/one")
    (projects_root(repo) / "a/one/spec.yaml").write_text("leanc_spec: 2\n", encoding="utf-8")
    code, lines = run_main(repo, ["--write-pins", "--only", "a/*"], FakePipeline(), capsys)
    observed = project_digest(repo, "a/one")
    assert code == 0 and lines == [f"pin written: a/one: pinned entry changed: digest {pinned} -> {observed}",
                                   "CORPUS PINS WRITTEN changed=1 projects=1"]
    assert load_pins(pins_file(repo))["a/one"].digest == observed


def test_write_pins_refuses_an_invalid_observed_entry(repo, capsys):
    before = pins_file(repo).read_text(encoding="utf-8")
    pipeline = FakePipeline({"a/one": _observe("a/one", "X", 11)})
    code, lines = run_main(repo, ["--write-pins"], pipeline, capsys)
    assert code == 1 and pins_file(repo).read_text(encoding="utf-8") == before
    assert "invalid pin: a/one: status 'X' is not a leanc status" in lines
    assert "pins not written: 0 project(s) without a result, 1 invalid entry" in lines
    assert lines[-1].startswith("CORPUS FAIL")


NON_UTF8 = os.fsdecode(b"\xff")


def _add_non_utf8_file(project):
    (project / NON_UTF8).write_bytes(b"x")


def _add_non_utf8_dir(project):
    (project / NON_UTF8).mkdir()


@pytest.mark.parametrize("plant", [_add_non_utf8_file, _add_non_utf8_dir])
def test_non_utf8_entry_name_is_refused_before_running(repo, capsys, plant):
    plant(projects_root(repo) / "b/two")
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert "b/two: name not UTF-8 '\\udcff'" in pipeline.stderr


def test_non_utf8_project_name_is_refused_before_running(repo, capsys):
    (projects_root(repo) / f"a/two{NON_UTF8}").mkdir()
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--only", "b/*"], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert "'a/two\\udcff': set or project name not UTF-8" in pipeline.stderr


@pytest.mark.parametrize("name", ["x\x1b[2K", "x\ny", "x\x7f", "x\u00a0y"])
def test_entry_name_that_is_not_printable_is_refused_before_running(repo, capsys, name):
    (projects_root(repo) / "b/two" / name).write_bytes(b"x")
    pipeline = FakePipeline()
    code, lines = run_main(repo, [], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert f"b/two: name not printable {ascii(name)}" in pipeline.stderr


def test_project_name_that_is_not_printable_is_refused_before_running(repo, capsys):
    (projects_root(repo) / "a/two\nCORPUS PASS projects=9").mkdir()
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--only", "b/*"], pipeline, capsys)
    assert code == 2 and lines == [] and pipeline.calls == []
    assert "'a/two\\nCORPUS PASS projects=9': set or project name not printable" in pipeline.stderr
    assert "\nCORPUS PASS" not in pipeline.stderr


def test_digest_covers_the_owner_execute_bit_only(repo):
    script = projects_root(repo) / "a/one/spec.yaml"
    plain = project_digest(repo, "a/one")
    script.chmod(0o655)
    assert project_digest(repo, "a/one") == plain
    script.chmod(0o744)
    executable = project_digest(repo, "a/one")
    script.chmod(0o700)
    assert executable != plain and project_digest(repo, "a/one") == executable
