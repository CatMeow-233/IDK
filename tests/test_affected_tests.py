from __future__ import annotations

import pytest
from affected_tests_support import (
    ALL_TESTS,
    ALWAYS_RUN_ONLY_PATHS,
    CONFTEST_TEXT,
    LOADS_LONELY,
    LOADS_LOW,
    TREE,
    beyond_always_run,
    write_files,
)

from scripts.affected_tests import (
    ALWAYS_RUN,
    FILES_PYTEST_LOADS_FOR_EVERY_TEST,
    Attribution,
    Repository,
    Selection,
    attribution_of,
    conftest_fixtures,
    select_tests,
)

UNATTRIBUTED_PATHS = (
    "Makefile",
    ".gitignore",
    "pyproject.toml",
    "setup.py",
    "leanc/data/runtime/trace.c",
    "leanc/data/templates/tool.py",
    "leanc/notes.txt",
    "scripts/table.json",
    "tests/data/table.json",
    "tests/sub/test_nested.py",
    "tests/fixtures",
    "tests/fixtures/README.md",
    "tests/fixtures/area_a",
    "examples",
    "docs/sub/page.md",
    "docs/figure.png",
    ".claude/settings.json",
    ".claude/rules/sub/page.md",
    "rules/page.md",
    "notes.md",
    "leanc/gone.py",
    "scripts/gone.py",
    "tests/gone_support.py",
)
DYNAMIC_TEST = "tests/test_dynamic.py"
REQUESTING_TEST = "tests/test_requests.py"
REQUESTS_NEEDS_VALUE = "def test_it(needs_value):\n    assert needs_value\n"
WAYS_TO_LOAD_LONELY_WITHOUT_AN_IMPORT_STATEMENT = {
    "importlib": "import importlib\n\nMODULE = importlib.import_module('leanc.lonely')\n",
    "importorskip": "import pytest\n\nMODULE = pytest.importorskip('leanc.lonely')\n",
    "dunder_import": "MODULE = __import__('leanc.lonely')\n",
    "runpy": "import runpy\n\nRESULT = runpy.run_module('leanc.lonely')\n",
    "monkeypatch_target": "def test_it(monkeypatch):\n    monkeypatch.setattr('leanc.lonely.ALONE', 2)\n",
    "shell_command": "COMMAND = 'python -m leanc.lonely'\n",
    "joined_flag": "import sys\n\nARGV = [sys.executable, '-mleanc.lonely']\n",
    "code_argument": "import sys\n\nARGV = [sys.executable, '-c', 'from leanc.lonely import ALONE']\n",
    "file_path": "import sys\n\nARGV = [sys.executable, 'leanc/lonely.py']\n",
    "file_path_in_parts": "from pathlib import Path\n\nSCRIPT = Path('leanc') / 'lonely.py'\n",
    "code_argument_from_the_package": "import sys\n\nARGV = [sys.executable, '-c', 'from leanc import lonely']\n",
    "code_argument_two_names": "CODE = 'from leanc import low as value, lonely\\nprint(lonely)'\n",
    "code_with_a_continued_line": "CODE = 'from leanc import low, \\\\\\n    lonely'\n",
    "code_with_a_comment_in_parentheses": "CODE = 'from leanc import (low,  # first\\n    lonely)'\n",
    "code_with_a_plain_import": "CODE = 'import os\\nimport leanc.lonely as alone\\n'\n",
    "file_path_in_a_command": "COMMAND = 'python leanc/lonely.py --flag'\n",
    "quoted_file_path_in_a_command": "COMMAND = 'python \"leanc/lonely.py\"'\n",
}
TEXT_THAT_ONLY_RESEMBLES_A_MODULE_NAME = "WORDS = ['leanc_lonely', '.leanc/lonely', 'xleanc.lonely', 'lonely.txt']\n"
FIXTURE_HEAD = "import pytest\n\n"
CONFTESTS_WHOSE_FIXTURE_USES_LONELY = {
    "import_inside_the_fixture": (
        FIXTURE_HEAD + "@pytest.fixture\ndef needs_value():\n    from leanc.lonely import ALONE\n\n    return ALONE\n"
    ),
    "two_dotted_imports": (
        "import leanc.lonely\nimport leanc.low\n"
        + FIXTURE_HEAD
        + "@pytest.fixture\ndef needs_value():\n    return leanc.lonely.ALONE\n"
    ),
    "fixture_with_another_name": (
        "from leanc.lonely import ALONE\n"
        + FIXTURE_HEAD
        + "@pytest.fixture(name='needs_value')\ndef _value():\n    return ALONE\n"
    ),
    "autouse_switched_off": (
        "from leanc.lonely import ALONE\n"
        + FIXTURE_HEAD
        + "@pytest.fixture(autouse=False)\ndef needs_value():\n    return ALONE\n"
    ),
    "through_a_support_module": (
        "from value_support import ALONE\n" + FIXTURE_HEAD + "@pytest.fixture\ndef needs_value():\n    return ALONE\n"
    ),
    "child_process": (
        "import sys\n"
        + FIXTURE_HEAD
        + "@pytest.fixture\ndef needs_value():\n    return [sys.executable, '-m', 'leanc.lonely']\n"
    ),
}
CONFTESTS_THAT_USE_LONELY_WHILE_IMPORTED = {
    "module_level_call": "from leanc.lonely import ALONE\n\nCOPY = [ALONE]\n",
    "conditional_import": "import sys\n\nif sys.platform:\n    from leanc.lonely import ALONE\n",
    "star_import": "from leanc.lonely import *\n",
    "decorator_argument": (
        "from leanc.lonely import ALONE\n"
        + FIXTURE_HEAD
        + "@pytest.fixture(params=[ALONE])\ndef needs_value(request):\n    return 1\n"
    ),
    "argument_default": "from leanc.lonely import ALONE\n\n\ndef helper(value=ALONE):\n    return value\n",
    "class_body": "from leanc.lonely import ALONE\n\n\nclass Holder:\n    VALUE = ALONE\n",
    "pytest_hook": "from leanc.lonely import ALONE\n\n\ndef pytest_collection_modifyitems(items):\n    return ALONE\n",
    "plugin_list": "pytest_plugins = ['leanc.lonely']\n",
    "fixture_named_by_an_expression": (
        "from leanc.lonely import ALONE\n"
        + FIXTURE_HEAD
        + "NAME = 'needs_value'\n\n\n@pytest.fixture(name=NAME)\ndef _value():\n    return ALONE\n"
    ),
}
CONFTESTS_WHOSE_FIXTURE_NAME_THE_ANALYSIS_CANNOT_READ = {
    "name_in_unpacked_keywords": (
        "from leanc.lonely import ALONE\n"
        + FIXTURE_HEAD
        + "NAME = 'needs_value'\n\n\n@pytest.fixture(**{'name': NAME})\ndef _value():\n    return ALONE\n"
    ),
    "decorator_kept_in_a_variable": (
        "from leanc.lonely import ALONE\n"
        + FIXTURE_HEAD
        + "named = pytest.fixture(name='needs_value')\n\n\n@named\ndef _value():\n    return ALONE\n"
    ),
    "decorator_imported_under_another_name": (
        "from pytest import fixture as provided\n\nfrom leanc.lonely import ALONE\n\n\n"
        "@provided\ndef needs_value():\n    return ALONE\n"
    ),
}
UNREADABLE_SOURCES = {"syntax": b"def (:\n", "bytes_outside_utf8": b"VALUE = '\xff'\n"}


@pytest.fixture
def tree(tmp_path):
    return write_files(tmp_path / "tree", TREE)


def test_no_change_selects_the_always_run_tests_only(tree):
    assert select_tests([], tree) == sorted(ALWAYS_RUN)


def test_a_module_change_selects_every_test_that_loads_it_through_imports_support_modules_or_a_child_process(tree):
    assert beyond_always_run(tree, "leanc/low.py") == LOADS_LOW


def test_a_module_in_the_middle_of_the_chain_does_not_select_the_tests_below_it(tree):
    assert beyond_always_run(tree, "leanc/mid.py") == LOADS_LOW - {"tests/test_low.py"}


def test_a_support_module_change_is_followed_through_the_support_module_that_imports_it(tree):
    assert beyond_always_run(tree, "tests/inner_support.py") == {"tests/test_through_support.py"}
    assert beyond_always_run(tree, "tests/outer_support.py") == {"tests/test_through_support.py"}


def test_a_changed_test_file_selects_itself(tree):
    assert beyond_always_run(tree, "tests/test_plain.py") == {"tests/test_plain.py"}


def test_a_deleted_test_file_selects_nothing_and_is_not_passed_to_pytest(tree):
    assert beyond_always_run(tree, "tests/test_deleted.py") == set()


def test_a_package_init_change_selects_the_tests_of_every_module_below_it(tree):
    assert beyond_always_run(tree, "leanc/pkg/__init__.py") == {"tests/test_leaf.py"}


def test_the_top_package_init_selects_every_test_that_loads_any_module_of_the_package(tree):
    (tree / "tests/conftest.py").write_text("")
    assert beyond_always_run(tree, "leanc/__init__.py") == LOADS_LOW | {"tests/test_leaf.py"} | LOADS_LONELY
    assert beyond_always_run(tree, "scripts/__init__.py") == LOADS_LONELY


def test_a_module_the_package_init_imports_selects_the_tests_of_its_sibling_modules(tree):
    assert beyond_always_run(tree, "leanc/pkg/exported.py") == {"tests/test_leaf.py"}


def test_a_scripts_module_change_selects_the_tests_that_import_it_or_start_it_with_dash_m(tree):
    assert beyond_always_run(tree, "scripts/tool.py") == LOADS_LONELY
    assert beyond_always_run(tree, "scripts/runner.py") == {"tests/test_runner.py"}
    assert beyond_always_run(tree, "leanc/lonely.py") == LOADS_LONELY


def test_the_main_module_of_a_package_started_with_dash_m_counts_as_loaded(tree):
    assert beyond_always_run(tree, "leanc/__main__.py") == {"tests/test_child.py"}


@pytest.mark.parametrize("way", sorted(WAYS_TO_LOAD_LONELY_WITHOUT_AN_IMPORT_STATEMENT))
def test_a_module_loaded_without_an_import_statement_selects_the_test(tree, way):
    write_files(tree, {DYNAMIC_TEST: WAYS_TO_LOAD_LONELY_WITHOUT_AN_IMPORT_STATEMENT[way]})
    assert beyond_always_run(tree, "leanc/lonely.py") == LOADS_LONELY | {DYNAMIC_TEST}


def test_text_that_only_resembles_a_module_name_loads_nothing(tree):
    write_files(tree, {DYNAMIC_TEST: TEXT_THAT_ONLY_RESEMBLES_A_MODULE_NAME})
    assert beyond_always_run(tree, "leanc/lonely.py") == LOADS_LONELY


def test_a_module_started_as_main_may_be_named_in_a_support_module(tree):
    child = "import sys\n\nfrom names_support import MODULE\n\nARGV = [sys.executable, '-m', MODULE]\n"
    write_files(tree, {"tests/names_support.py": "MODULE = 'leanc'\n", DYNAMIC_TEST: child})
    assert beyond_always_run(tree, "leanc/__main__.py") == {"tests/test_child.py", DYNAMIC_TEST}


def test_a_compiler_flag_that_starts_with_the_module_flag_starts_no_module(tree):
    write_files(tree, {DYNAMIC_TEST: "FLAGS = ['-m32', '-march=native']\nPROGRAM = 'leanc'\n"})
    assert beyond_always_run(tree, "leanc/__main__.py") == {"tests/test_child.py"}


def test_a_module_a_conftest_fixture_uses_selects_the_tests_that_request_the_fixture(tree):
    assert beyond_always_run(tree, "leanc/probed.py") == {"tests/test_marked.py", "tests/test_copies_an_example.py"}


def test_a_module_an_autouse_fixture_uses_selects_every_test(tree):
    assert beyond_always_run(tree, "leanc/autoused.py") == ALL_TESTS


def test_the_fixtures_of_a_conftest_carry_what_their_helpers_and_the_fixtures_they_request_use():
    fixtures = {name: fixture for fixture in conftest_fixtures(CONFTEST_TEXT) for name in fixture.names}
    assert fixtures["_every_test"].used_by_every_test and not fixtures["needs_tool"].used_by_every_test
    assert "leanc.probed.probe" in fixtures["needs_tool"].uses.imports
    assert "leanc.probed.probe" in fixtures["example_copy"].uses.imports
    assert "leanc.autoused.switch" not in fixtures["needs_tool"].uses.imports
    assert "examples" in fixtures["example_copy"].uses.string_parts
    assert "examples" not in fixtures["needs_tool"].uses.string_parts


def test_a_path_a_conftest_only_assigns_at_module_level_is_read_by_the_fixtures_that_use_it_not_by_every_test():
    on_import = conftest_fixtures(CONFTEST_TEXT)[0]
    assert on_import.used_by_every_test and on_import.uses.string_parts == frozenset()


@pytest.mark.parametrize("shape", sorted(CONFTESTS_WHOSE_FIXTURE_USES_LONELY))
def test_a_module_a_fixture_uses_selects_exactly_the_tests_that_request_it_whatever_the_shape(tree, shape):
    support = {"tests/value_support.py": "from leanc.lonely import ALONE\n"}
    conftest = {"tests/conftest.py": CONFTESTS_WHOSE_FIXTURE_USES_LONELY[shape]}
    write_files(tree, {**support, **conftest, REQUESTING_TEST: REQUESTS_NEEDS_VALUE})
    assert beyond_always_run(tree, "leanc/lonely.py") == LOADS_LONELY | {REQUESTING_TEST}


@pytest.mark.parametrize("shape", sorted(CONFTESTS_THAT_USE_LONELY_WHILE_IMPORTED))
def test_a_module_the_conftest_uses_while_imported_or_in_a_fixture_of_unknown_name_selects_every_test(tree, shape):
    write_files(tree, {"tests/conftest.py": CONFTESTS_THAT_USE_LONELY_WHILE_IMPORTED[shape]})
    assert beyond_always_run(tree, "leanc/lonely.py") == ALL_TESTS


@pytest.mark.parametrize("shape", sorted(CONFTESTS_WHOSE_FIXTURE_NAME_THE_ANALYSIS_CANNOT_READ))
def test_a_decorated_conftest_function_the_analysis_cannot_name_counts_for_every_test(tree, shape):
    write_files(tree, {"tests/conftest.py": CONFTESTS_WHOSE_FIXTURE_NAME_THE_ANALYSIS_CANNOT_READ[shape]})
    assert beyond_always_run(tree, "leanc/lonely.py") == ALL_TESTS


def test_a_support_module_a_fixture_imports_selects_the_tests_that_request_the_fixture(tree):
    conftest = CONFTESTS_WHOSE_FIXTURE_USES_LONELY["through_a_support_module"]
    support = {"tests/value_support.py": "from leanc.lonely import ALONE\n"}
    write_files(tree, {**support, "tests/conftest.py": conftest, REQUESTING_TEST: REQUESTS_NEEDS_VALUE})
    assert beyond_always_run(tree, "tests/value_support.py") == {REQUESTING_TEST}


def test_a_fixture_looked_up_by_a_computed_name_counts_as_every_fixture(tree):
    lookup = "def test_it(request):\n    assert request.getfixturevalue('needs_' + 'tool') is None\n"
    literal = "def test_it(request):\n    assert request.getfixturevalue('example_copy')\n"
    write_files(tree, {DYNAMIC_TEST: lookup, "tests/test_literal_lookup.py": literal})
    requesting = {"tests/test_marked.py", "tests/test_copies_an_example.py", "tests/test_literal_lookup.py"}
    assert beyond_always_run(tree, "leanc/probed.py") == requesting | {DYNAMIC_TEST}


def test_fixture_data_selects_the_tests_whose_support_module_names_its_directory(tree):
    assert beyond_always_run(tree, "tests/fixtures/area_a/data.txt") == {"tests/test_through_support.py"}
    assert beyond_always_run(tree, "tests/fixtures/area_a/added/new.txt") == {"tests/test_through_support.py"}


def test_fixture_data_selects_the_tests_that_load_a_scripts_module_naming_its_directory(tree):
    assert beyond_always_run(tree, "tests/fixtures/area_b/data.txt") == LOADS_LONELY


def test_fixture_data_selects_a_test_that_names_the_directory_across_its_own_text_and_a_support_module(tree):
    split = "from pathlib import Path\n\nfrom area_support import AREA\n\nDATA = Path('tests') / 'fixtures' / AREA\n"
    whole = "DATA = 'tests/fixtures/area_c/data.txt'\n"
    names = {"tests/area_support.py": "AREA = 'area_c'\n", "tests/test_split.py": split, "tests/test_whole.py": whole}
    write_files(tree, names)
    assert beyond_always_run(tree, "tests/fixtures/area_c/data.txt") == {"tests/test_split.py", "tests/test_whole.py"}


def test_fixture_data_selects_a_test_that_names_the_directory_inside_a_command(tree):
    write_files(tree, {DYNAMIC_TEST: "COMMAND = 'ls tests/fixtures/area_c && true'\n"})
    assert beyond_always_run(tree, "tests/fixtures/area_c/data.txt") == {DYNAMIC_TEST}


def test_fixture_data_selects_a_test_that_names_the_directory_next_to_letters_outside_ascii(tree):
    beside = "NOTE = '\u898b tests/fixtures/area_c\u76ee\u9304'\n"
    write_files(tree, {DYNAMIC_TEST: beside, "tests/test_whole.py": "DATA = 'tests/fixtures/area_c/data.txt'\n"})
    assert beyond_always_run(tree, "tests/fixtures/area_c/data.txt") == {DYNAMIC_TEST, "tests/test_whole.py"}


def test_a_module_no_test_loads_selects_the_full_suite(tree):
    write_files(tree, {"leanc/unloaded.py": "VALUE = 1\n"})
    assert set(select_tests(["leanc/unloaded.py"], tree)) == ALL_TESTS
    assert Selection(Repository(tree), ("leanc/unloaded.py",)).full_suite_causes == ["leanc/unloaded.py"]


def test_fixture_data_no_test_names_selects_the_full_suite(tree):
    assert set(select_tests(["tests/fixtures/area_c/data.txt"], tree)) == ALL_TESTS
    assert Selection(Repository(tree), ("tests/fixtures/area_c/data.txt",)).full_suite_causes == [
        "tests/fixtures/area_c/data.txt"
    ]


def test_an_example_file_selects_the_tests_that_spell_the_word_or_request_a_fixture_that_reads_examples(tree):
    assert beyond_always_run(tree, "examples/demo/spec.yaml") == {
        "tests/test_copies_an_example.py",
        "tests/test_spells_the_word.py",
    }


def test_an_example_file_selects_the_full_suite_when_no_test_reads_examples(tree):
    for path in ("tests/test_copies_an_example.py", "tests/test_spells_the_word.py"):
        (tree / path).unlink()
    remaining = ALL_TESTS - {"tests/test_copies_an_example.py", "tests/test_spells_the_word.py"}
    assert set(select_tests(["examples/demo/spec.yaml"], tree)) == remaining


@pytest.mark.parametrize("path", UNATTRIBUTED_PATHS)
def test_a_path_without_an_attribution_selects_the_full_suite(tree, path):
    assert set(select_tests([path], tree)) == ALL_TESTS
    assert Selection(Repository(tree), (path,)).full_suite_causes == [path]


@pytest.mark.parametrize("path", FILES_PYTEST_LOADS_FOR_EVERY_TEST)
def test_a_file_pytest_loads_for_every_test_selects_the_full_suite(tree, path):
    write_files(tree, {path: (tree / path).read_text() if (tree / path).is_file() else ""})
    assert set(select_tests([path], tree)) == ALL_TESTS


def test_the_empty_path_has_no_narrower_attribution():
    assert attribution_of("") is Attribution.FULL_SUITE


def test_one_unattributed_path_among_attributed_ones_selects_the_full_suite(tree):
    assert set(select_tests(["tests/test_plain.py", "README.md", "Makefile"], tree)) == ALL_TESTS


@pytest.mark.parametrize("path", ALWAYS_RUN_ONLY_PATHS)
def test_a_document_no_test_reads_selects_the_always_run_tests_only(tree, path):
    assert select_tests([path], tree) == sorted(ALWAYS_RUN)


def test_changes_are_added_up(tree):
    changed = ("tests/test_plain.py", "leanc/pkg/leaf.py", "tests/fixtures/area_a/data.txt", "README.md")
    assert beyond_always_run(tree, *changed) == {
        "tests/test_plain.py",
        "tests/test_leaf.py",
        "tests/test_through_support.py",
    }


@pytest.mark.parametrize("kind", sorted(UNREADABLE_SOURCES))
def test_a_file_that_does_not_parse_stops_the_selection_with_its_name(tree, kind):
    (tree / "leanc/broken.py").write_bytes(UNREADABLE_SOURCES[kind])
    with pytest.raises(SyntaxError) as raised:
        select_tests(["leanc/low.py"], tree)
    assert raised.value.filename == "leanc/broken.py"
