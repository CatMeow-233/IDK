from __future__ import annotations

from pathlib import Path

from scripts.affected_tests import ALWAYS_RUN, select_tests

CONFTEST_TEXT = """
from pathlib import Path

import pytest

from leanc.autoused import switch
from leanc.probed import probe

EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture(autouse=True)
def _every_test():
    switch()


def _probed():
    return probe()


@pytest.fixture
def needs_tool():
    _probed()


@pytest.fixture
def example_copy(needs_tool):
    return EXAMPLES
"""
TREE = {
    "leanc/__init__.py": "",
    "leanc/__main__.py": "from leanc.mid import VALUE\n",
    "leanc/low.py": "VALUE = 1\n",
    "leanc/mid.py": "from leanc.low import VALUE\n",
    "leanc/lonely.py": "ALONE = 1\n",
    "leanc/autoused.py": "def switch():\n    return None\n",
    "leanc/probed.py": "def probe():\n    return None\n",
    "leanc/pkg/__init__.py": "from leanc.pkg.exported import NAME\n",
    "leanc/pkg/exported.py": "NAME = 'n'\n",
    "leanc/pkg/leaf.py": "LEAF = 1\n",
    "scripts/__init__.py": "",
    "scripts/tool.py": "from leanc.lonely import ALONE\n\nDATA = 'tests/fixtures/area_b'\n",
    "scripts/runner.py": "import sys\n\nARGV = [sys.executable, '-m', 'scripts.tool']\n",
    "tests/conftest.py": CONFTEST_TEXT,
    "tests/inner_support.py": "from leanc.mid import VALUE\n",
    "tests/outer_support.py": (
        "from pathlib import Path\n\nfrom inner_support import VALUE\n\n"
        "AREA = Path(__file__).parent / 'fixtures' / 'area_a'\n"
    ),
    "tests/test_low.py": "from leanc.low import VALUE\n",
    "tests/test_mid.py": "from leanc.mid import VALUE\n",
    "tests/test_leaf.py": "from leanc.pkg.leaf import LEAF\n",
    "tests/test_through_support.py": "from outer_support import VALUE\n",
    "tests/test_tool.py": "from scripts.tool import DATA\n",
    "tests/test_runner.py": "from scripts.runner import ARGV\n",
    "tests/test_child.py": "import sys\n\nARGV = [sys.executable, '-m', 'leanc']\n",
    "tests/test_copies_an_example.py": "def test_it(example_copy):\n    assert example_copy\n",
    "tests/test_marked.py": "import pytest\n\npytestmark = pytest.mark.usefixtures('needs_tool')\n",
    "tests/test_plain.py": "def test_it():\n    assert True\n",
    "tests/test_spells_the_word.py": "def test_examples_are_listed():\n    assert True\n",
    "tests/fixtures/area_a/data.txt": "a\n",
    "tests/fixtures/area_b/data.txt": "b\n",
    "tests/fixtures/area_c/data.txt": "c\n",
    "examples/demo/spec.yaml": "leanc_spec: 1\n",
}
ALL_TESTS = {path for path in TREE if path.startswith("tests/test_")}
LOADS_LOW = {
    "tests/test_low.py",
    "tests/test_mid.py",
    "tests/test_through_support.py",
    "tests/test_child.py",
}
LOADS_LONELY = {"tests/test_tool.py", "tests/test_runner.py"}
ALWAYS_RUN_ONLY_PATHS = (
    "README.md",
    "README.zh-Hans.md",
    "README.zh-Hant.md",
    "LICENSE",
    "CLAUDE.md",
    "constraints.toml",
    "docs/trust-model.md",
    ".claude/rules/lean.md",
)


def write_files(root: Path, files: dict[str, str]) -> Path:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def beyond_always_run(root: Path, *changed: str) -> set[str]:
    return set(select_tests(list(changed), root)) - set(ALWAYS_RUN)
