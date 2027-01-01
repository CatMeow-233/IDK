from __future__ import annotations

import argparse
import ast
import os
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from enum import Enum
from functools import cached_property
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parent.parent
IMPORT_ROOTS = ("leanc", "scripts")
TESTS_DIR = "tests"
FIXTURES_DIR = "fixtures"
EXAMPLES_DIR = "examples"
DOCS_DIR = "docs"
AGENT_DIR = ".claude"
DIRS_OF_DOCUMENTS = ((DOCS_DIR,), (AGENT_DIR, "rules"))
PACKAGE_DATA_DIR = ("leanc", "data")
CONFTEST = "tests/conftest.py"
ALWAYS_RUN = (
    "tests/test_architecture.py",
    "tests/test_constraints.py",
    "tests/test_merge_gate.py",
    "tests/test_affected_tests_repository.py",
    "tests/test_rule_files.py",
    "tests/test_guide_documents.py",
)
FILES_PYTEST_LOADS_FOR_EVERY_TEST = (CONFTEST, "tests/__init__.py")
DOCUMENTS_NO_TEST_READS = ("README.md", "README.zh-Hans.md", "README.zh-Hant.md", "LICENSE")
FILES_ONLY_ALWAYS_RUN_TESTS_READ = ("CLAUDE.md", "constraints.toml")
DOCUMENT_SUFFIX = ".md"
PYTHON_SUFFIX = ".py"
TEST_PREFIX = "test_"
PACKAGE_INIT = "__init__"
MAIN_MODULE = "__main__"
MODULE_RUN_FLAG = "-m"
STAR_IMPORT = "*"
FIXTURE_DECORATOR = "fixture"
FIXTURE_NAME_KEYWORD = "name"
AUTOUSE_KEYWORD = "autouse"
HOOK_PREFIX = "pytest_"
FIXTURE_LOOKUP_BY_NAME = "getfixturevalue"
MODULE_LEVEL_CODE = "<module-level code>"
ROOT_MODULES = "|".join(IMPORT_ROOTS)
DOTTED_MODULE = rf"(?:{ROOT_MODULES})(?:\.[A-Za-z_]\w*)*"
MODULE_NAMED_IN_TEXT = re.compile(rf"(?<![\w.])(?:{MODULE_RUN_FLAG})?({DOTTED_MODULE})(?!\w)")
NAMES_IMPORTED_FROM_A_MODULE_IN_TEXT = re.compile(rf"\bfrom\s+({DOTTED_MODULE})\s+import\s+\(?([\w\s,]*)")
MODULE_RUN_FLAG_IN_TEXT = re.compile(rf"(?<!\S){MODULE_RUN_FLAG}(?=\s*(?:{ROOT_MODULES})\b|$)")
PATH_SEPARATOR = "/"
PATH_PART_IN_TEXT = re.compile(r"[\w.\-]+", re.ASCII)
IMPORT_KEYWORD = "import"
SUITE_MODULE = "scripts.sharded_suite"
DESCRIPTION = (
    "select the tests a change can affect: the import graph of leanc and scripts for Python, the tests that name "
    "a fixture or example directory for data, the full suite for every path without such an attribution"
)
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
IMPORT_NODES = (ast.Import, ast.ImportFrom)


class Attribution(Enum):
    FULL_SUITE = "full suite"
    IMPORT_GRAPH = "tests that load the module, directly or through other modules"
    TEST_FILE = "the test file itself"
    TEST_SUPPORT = "tests that import the support module, directly or through other support modules"
    FIXTURE_DATA = "tests that name the fixture directory"
    EXAMPLE_DATA = "tests that name the examples directory"
    ALWAYS_RUN_ONLY = "no test beyond the always-run ones reads the file"


DATA_ATTRIBUTIONS = (Attribution.FIXTURE_DATA, Attribution.EXAMPLE_DATA)


@dataclass(frozen=True)
class ParsedSource:
    imports: frozenset[str]
    modules_named_in_strings: frozenset[str]
    starts_a_module_as_main: bool
    string_parts: frozenset[str]
    identifiers: frozenset[str]
    mentions_examples: bool
    requests_fixtures_by_computed_name: bool


@dataclass(frozen=True)
class Fixture:
    names: frozenset[str]
    used_by_every_test: bool
    uses: ParsedSource


@dataclass(frozen=True)
class Closure:
    paths: frozenset[str]
    uses: ParsedSource


def attribution_of(path: str) -> Attribution:
    parts = PurePosixPath(path).parts
    if not parts or path in FILES_PYTEST_LOADS_FOR_EVERY_TEST or parts[:2] == PACKAGE_DATA_DIR:
        return Attribution.FULL_SUITE
    if parts[:2] == (TESTS_DIR, FIXTURES_DIR):
        return Attribution.FIXTURE_DATA if len(parts) > 3 else Attribution.FULL_SUITE
    if parts[0] == EXAMPLES_DIR and len(parts) > 1:
        return Attribution.EXAMPLE_DATA
    if path.endswith(PYTHON_SUFFIX):
        return _python_attribution(parts)
    if _only_always_run_tests_read(parts):
        return Attribution.ALWAYS_RUN_ONLY
    return Attribution.FULL_SUITE


def _python_attribution(parts: tuple[str, ...]) -> Attribution:
    if parts[0] == TESTS_DIR and len(parts) == 2:
        return Attribution.TEST_FILE if parts[1].startswith(TEST_PREFIX) else Attribution.TEST_SUPPORT
    return Attribution.IMPORT_GRAPH if parts[0] in IMPORT_ROOTS else Attribution.FULL_SUITE


def _only_always_run_tests_read(parts: tuple[str, ...]) -> bool:
    if len(parts) == 1:
        return parts[0] in DOCUMENTS_NO_TEST_READS + FILES_ONLY_ALWAYS_RUN_TESTS_READ
    return parts[:-1] in DIRS_OF_DOCUMENTS and parts[-1].endswith(DOCUMENT_SUFFIX)


def _walked(nodes: list[ast.AST]) -> list[ast.AST]:
    return [inner for node in nodes for inner in ast.walk(node)]


def _imports(walked: list[ast.AST]) -> set[str]:
    found: set[str] = set()
    for node in walked:
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def _strings(walked: list[ast.AST]) -> list[str]:
    return [node.value for node in walked if isinstance(node, ast.Constant) and isinstance(node.value, str)]


def _identifiers(walked: list[ast.AST]) -> set[str]:
    names = {node.id for node in walked if isinstance(node, ast.Name)}
    return names | {node.arg for node in walked if isinstance(node, ast.arg)}


def _is_text(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _looks_a_fixture_up_by_a_computed_name(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    return node.func.attr == FIXTURE_LOOKUP_BY_NAME and not (node.args and _is_text(node.args[0]))


def _imports_of_the_code_in(value: str) -> set[str]:
    if IMPORT_KEYWORD not in value:
        return set()
    try:
        code = ast.parse(value)
    except (SyntaxError, ValueError):
        return set()
    return _imports(_walked([code]))


def _modules_named_in(value: str) -> set[str]:
    named = {found.group(1) for found in MODULE_NAMED_IN_TEXT.finditer(value)} | _imports_of_the_code_in(value)
    for found in NAMES_IMPORTED_FROM_A_MODULE_IN_TEXT.finditer(value):
        imported = [words[0] for words in map(str.split, found.group(2).split(",")) if words]
        named.update(f"{found.group(1)}.{name}" for name in imported)
    return named


def _path_parts_in(value: str) -> list[str]:
    return PATH_PART_IN_TEXT.findall(value) if PATH_SEPARATOR in value else [value]


def _parsed(nodes: list[ast.AST], *, mentions_examples: bool = False) -> ParsedSource:
    walked = _walked(nodes)
    strings = _strings(walked)
    return ParsedSource(
        imports=frozenset(_imports(walked)),
        modules_named_in_strings=frozenset(name for value in strings for name in _modules_named_in(value)),
        starts_a_module_as_main=any(MODULE_RUN_FLAG_IN_TEXT.search(value) for value in strings),
        string_parts=frozenset(part for value in strings for part in _path_parts_in(value)),
        identifiers=frozenset(_identifiers(walked)),
        mentions_examples=mentions_examples,
        requests_fixtures_by_computed_name=any(_looks_a_fixture_up_by_a_computed_name(node) for node in walked),
    )


def _parsed_file(data: bytes, name: str) -> ParsedSource:
    return _parsed([ast.parse(data, filename=name)], mentions_examples=EXAMPLES_DIR.encode() in data)


def _merged(sources: list[ParsedSource]) -> ParsedSource:
    return ParsedSource(
        imports=frozenset().union(*(source.imports for source in sources)),
        modules_named_in_strings=frozenset().union(*(source.modules_named_in_strings for source in sources)),
        starts_a_module_as_main=any(source.starts_a_module_as_main for source in sources),
        string_parts=frozenset().union(*(source.string_parts for source in sources)),
        identifiers=frozenset().union(*(source.identifiers for source in sources)),
        mentions_examples=any(source.mentions_examples for source in sources),
        requests_fixtures_by_computed_name=any(source.requests_fixtures_by_computed_name for source in sources),
    )


def _names_bound_by_imports(tree: ast.Module) -> dict[str, set[str]]:
    bound: dict[str, set[str]] = defaultdict(set)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                bound[alias.asname or alias.name].add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bound[alias.asname or alias.name.partition(".")[0]].add(alias.name)
    return bound


def _decorates_a_fixture(decorator: ast.expr) -> bool:
    called = decorator.func if isinstance(decorator, ast.Call) else decorator
    return FIXTURE_DECORATOR in (getattr(called, "attr", None), getattr(called, "id", None))


def _fixture_keyword_values(function: ast.stmt, keyword_name: str) -> list[ast.expr]:
    decorators = [decorator for decorator in function.decorator_list if _decorates_a_fixture(decorator)]
    calls = [decorator for decorator in decorators if isinstance(decorator, ast.Call)]
    return [keyword.value for call in calls for keyword in call.keywords if keyword.arg == keyword_name]


def _names_the_fixture_readably(decorator: ast.expr) -> bool:
    keywords = decorator.keywords if isinstance(decorator, ast.Call) else []
    names = [keyword.value for keyword in keywords if keyword.arg in (FIXTURE_NAME_KEYWORD, None)]
    return _decorates_a_fixture(decorator) and all(map(_is_text, names))


def _is_decorated_or_hook(node: ast.stmt) -> bool:
    return isinstance(node, FUNCTION_NODES) and (bool(node.decorator_list) or node.name.startswith(HOOK_PREFIX))


def _fixture_names(function: ast.stmt) -> set[str]:
    aliases = [value.value for value in _fixture_keyword_values(function, FIXTURE_NAME_KEYWORD) if _is_text(value)]
    return {function.name, *aliases}


def _used_by_every_test(function: ast.stmt) -> bool:
    autouse = _fixture_keyword_values(function, AUTOUSE_KEYWORD)
    switched_off = [value for value in autouse if isinstance(value, ast.Constant) and value.value is False]
    name_unknown = not all(map(_names_the_fixture_readably, function.decorator_list))
    return len(autouse) > len(switched_off) or name_unknown or function.name.startswith(HOOK_PREFIX)


def _definitions(tree: ast.Module) -> dict[str, ast.stmt]:
    found: dict[str, ast.stmt] = {}
    for node in tree.body:
        if isinstance(node, FUNCTION_NODES):
            found.update(dict.fromkeys(_fixture_names(node), node))
        elif isinstance(node, ast.ClassDef):
            found[node.name] = node
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found.update({name.id: node for name in _walked(targets) if isinstance(name, ast.Name)})
    return found


def _run_while_the_conftest_is_imported(tree: ast.Module) -> list[ast.AST]:
    run: list[ast.AST] = []
    for node in tree.body:
        if isinstance(node, FUNCTION_NODES):
            keyword_defaults = [default for default in node.args.kw_defaults if default is not None]
            run.extend([*node.decorator_list, *node.args.defaults, *keyword_defaults])
        elif not isinstance(node, IMPORT_NODES):
            run.append(node)
    return run


def _reached(start: list[ast.AST], definitions: dict[str, ast.stmt]) -> list[ast.AST]:
    reached: list[ast.AST] = []
    seen: set[str] = set()
    frontier = list(start)
    while frontier:
        node = frontier.pop()
        reached.append(node)
        for name in _identifiers(_walked([node])) - seen:
            seen.add(name)
            if name in definitions:
                frontier.append(definitions[name])
    return reached


def _fixture(names: set[str], start: list[ast.AST], tree: ast.Module, *, every_test: bool, reads_data: bool) -> Fixture:
    bound = _names_bound_by_imports(tree)
    uses = _parsed(_reached(start, _definitions(tree)))
    through_names = {module for name in uses.identifiers | {STAR_IMPORT} for module in bound.get(name, ())}
    string_parts = uses.string_parts if reads_data else frozenset()
    narrowed = replace(uses, imports=uses.imports | through_names, string_parts=string_parts, identifiers=frozenset())
    return Fixture(frozenset(names), every_test, narrowed)


def conftest_fixtures(text: str | bytes) -> tuple[Fixture, ...]:
    tree = ast.parse(text, filename=CONFTEST)
    on_import = _run_while_the_conftest_is_imported(tree)
    functions = [node for node in tree.body if _is_decorated_or_hook(node)]
    return (
        _fixture({MODULE_LEVEL_CODE}, on_import, tree, every_test=True, reads_data=False),
        *(
            _fixture(_fixture_names(node), [node], tree, every_test=_used_by_every_test(node), reads_data=True)
            for node in functions
        ),
    )


def _module_name(relative: PurePosixPath) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == PACKAGE_INIT:
        parts.pop()
    return ".".join(parts)


def _data_directory(path: str) -> tuple[str, ...]:
    parts = PurePosixPath(path).parts
    return parts[:3] if attribution_of(path) is Attribution.FIXTURE_DATA else parts[:1]


def _names_directory(directory: tuple[str, ...], string_parts: frozenset[str], *, mentions_examples: bool) -> bool:
    if directory[0] == EXAMPLES_DIR:
        return EXAMPLES_DIR in string_parts or mentions_examples
    return {FIXTURES_DIR, directory[2]} <= string_parts


@dataclass(frozen=True)
class Repository:
    root: Path

    def _sources(self, paths: list[Path]) -> dict[str, ParsedSource]:
        named = {path.relative_to(self.root).as_posix(): path for path in paths}
        return {name: _parsed_file(path.read_bytes(), name) for name, path in named.items()}

    @cached_property
    def module_sources(self) -> dict[str, ParsedSource]:
        paths = [path for name in IMPORT_ROOTS for path in sorted((self.root / name).rglob("*" + PYTHON_SUFFIX))]
        return self._sources(paths)

    @cached_property
    def modules(self) -> dict[str, ParsedSource]:
        return {_module_name(PurePosixPath(path)): source for path, source in self.module_sources.items()}

    @cached_property
    def module_path_parts(self) -> dict[str, frozenset[str]]:
        return {_module_name(PurePosixPath(path)): frozenset(PurePosixPath(path).parts) for path in self.module_sources}

    @cached_property
    def test_dir_sources(self) -> dict[str, ParsedSource]:
        return self._sources(sorted((self.root / TESTS_DIR).glob("*" + PYTHON_SUFFIX)))

    @cached_property
    def test_files(self) -> list[str]:
        return [path for path in self.test_dir_sources if PurePosixPath(path).name.startswith(TEST_PREFIX)]

    @cached_property
    def fixtures(self) -> tuple[Fixture, ...]:
        conftest = self.root / CONFTEST
        return conftest_fixtures(conftest.read_bytes()) if conftest.is_file() else ()

    def module_of(self, path: str) -> str | None:
        name = _module_name(PurePosixPath(path))
        return name if name in self.modules else None

    def with_ancestor_packages(self, name: str) -> set[str]:
        while name and name not in self.modules:
            name = name.rpartition(".")[0]
        found = set()
        while name:
            if name in self.modules:
                found.add(name)
            name = name.rpartition(".")[0]
        return found

    def loaded_by_imports(self, names: frozenset[str] | set[str]) -> set[str]:
        return {module for name in names for module in self.with_ancestor_packages(name)}

    def started_by_file_path(self, string_parts: frozenset[str]) -> set[str]:
        if not any(part.endswith(PYTHON_SUFFIX) for part in string_parts):
            return set()
        return {module for module, parts in self.module_path_parts.items() if parts <= string_parts}

    def loaded_by(self, source: ParsedSource) -> set[str]:
        in_strings = source.modules_named_in_strings
        as_main = {f"{name}.{MAIN_MODULE}" for name in in_strings} if source.starts_a_module_as_main else set()
        by_path = self.started_by_file_path(source.string_parts)
        return self.loaded_by_imports(source.imports | in_strings | as_main | by_path)

    @cached_property
    def dependents(self) -> dict[str, set[str]]:
        found: dict[str, set[str]] = defaultdict(set)
        for module, source in self.modules.items():
            for loaded in self.loaded_by(source) - {module}:
                found[loaded].add(module)
        return found

    def impacted_by(self, changed: set[str]) -> set[str]:
        impacted = set(changed)
        frontier = list(changed)
        while frontier:
            for dependent in self.dependents.get(frontier.pop(), ()):
                if dependent not in impacted:
                    impacted.add(dependent)
                    frontier.append(dependent)
        return impacted

    def test_dir_files_imported_by(self, source: ParsedSource) -> set[str]:
        named = {f"{TESTS_DIR}/{name.partition('.')[0]}{PYTHON_SUFFIX}" for name in source.imports}
        return named & self.test_dir_sources.keys()

    def test_dir_closure(self, paths: set[str]) -> set[str]:
        closure = set(paths)
        frontier = list(paths)
        while frontier:
            for imported in self.test_dir_files_imported_by(self.test_dir_sources[frontier.pop()]) - closure:
                closure.add(imported)
                frontier.append(imported)
        return closure


@dataclass(frozen=True)
class Selection:
    repository: Repository
    changed_files: tuple[str, ...]

    def _requested_fixtures(self, uses: ParsedSource) -> list[Fixture]:
        named = uses.identifiers | uses.string_parts
        every = uses.requests_fixtures_by_computed_name
        fixtures = self.repository.fixtures
        return [fixture for fixture in fixtures if fixture.used_by_every_test or every or fixture.names & named]

    def _closure(self, test: str) -> Closure:
        repository = self.repository
        paths = repository.test_dir_closure({test})
        while True:
            in_files = _merged([repository.test_dir_sources[path] for path in sorted(paths)])
            fixtures = self._requested_fixtures(in_files)
            imported = {path for fixture in fixtures for path in repository.test_dir_files_imported_by(fixture.uses)}
            widened = repository.test_dir_closure(paths | imported)
            if widened == paths:
                return Closure(frozenset(paths), _merged([in_files, *(fixture.uses for fixture in fixtures)]))
            paths = widened

    @cached_property
    def closures(self) -> dict[str, Closure]:
        return {test: self._closure(test) for test in self.repository.test_files}

    @cached_property
    def loaded_modules(self) -> dict[str, set[str]]:
        return {test: self.repository.loaded_by(closure.uses) for test, closure in self.closures.items()}

    def tests_loading(self, modules: set[str]) -> set[str]:
        impacted = self.repository.impacted_by(modules)
        return {test for test, loaded in self.loaded_modules.items() if loaded & impacted}

    def tests_reading(self, directory: tuple[str, ...]) -> set[str]:
        readers = {
            name
            for name, source in self.repository.modules.items()
            if _names_directory(directory, source.string_parts, mentions_examples=False)
        }
        named_by_the_test = {
            test
            for test, closure in self.closures.items()
            if _names_directory(directory, closure.uses.string_parts, mentions_examples=closure.uses.mentions_examples)
        }
        return named_by_the_test | self.tests_loading(readers)

    @cached_property
    def tests_by_data_directory(self) -> dict[tuple[str, ...], set[str]]:
        data = [path for path in self.changed_files if attribution_of(path) in DATA_ATTRIBUTIONS]
        return {directory: self.tests_reading(directory) for directory in {_data_directory(path) for path in data}}

    def tests_for(self, path: str) -> set[str] | None:
        attribution = attribution_of(path)
        module = self.repository.module_of(path) if attribution is Attribution.IMPORT_GRAPH else None
        if attribution is Attribution.ALWAYS_RUN_ONLY:
            return set()
        if module is not None:
            return self.tests_loading({module}) or None
        if attribution is Attribution.TEST_FILE:
            return {path} & set(self.repository.test_files)
        if attribution is Attribution.TEST_SUPPORT and path in self.repository.test_dir_sources:
            return {test for test, closure in self.closures.items() if path in closure.paths}
        if attribution in DATA_ATTRIBUTIONS:
            return self.tests_by_data_directory[_data_directory(path)] or None
        return None

    @cached_property
    def tests_by_path(self) -> dict[str, set[str] | None]:
        return {path: self.tests_for(path) for path in sorted(set(self.changed_files))}

    @cached_property
    def full_suite_causes(self) -> list[str]:
        return [path for path, tests in self.tests_by_path.items() if tests is None]

    @cached_property
    def tests(self) -> list[str]:
        if self.full_suite_causes:
            return sorted(self.repository.test_files)
        return sorted(set(ALWAYS_RUN).union(*self.tests_by_path.values()))


def select_tests(changed_files: list[str], root: Path = REPO) -> list[str]:
    return Selection(Repository(root), tuple(changed_files)).tests


def _git_paths(command: str, *arguments: str) -> list[str]:
    listed = subprocess.run(["git", command, "-z", *arguments], cwd=REPO, stdout=subprocess.PIPE, text=True, check=True)
    return [path for path in listed.stdout.split("\0") if path]


def _changed_files(base: str) -> list[str]:
    untracked = _git_paths("ls-files", "--others", "--exclude-standard")
    return sorted({*_git_paths("diff", "--name-only", "--no-renames", base), *untracked})


def main() -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--base", default="HEAD", help="git revision to diff against (default: HEAD)")
    parser.add_argument("--run", action="store_true", help="run the selection with scripts.sharded_suite")
    args = parser.parse_args()
    selection = Selection(Repository(REPO), tuple(_changed_files(args.base)))
    for path in selection.full_suite_causes:
        print(f"full suite: no narrower attribution for {path}", file=sys.stderr)
    print("\n".join(selection.tests))
    if not args.run:
        return 0
    sys.stdout.flush()
    os.chdir(REPO)
    own_scripts_and_leanc = os.environ | {"PYTHONPATH": str(REPO)}
    os.execve(sys.executable, [sys.executable, "-m", SUITE_MODULE, *selection.tests], own_scripts_and_leanc)


if __name__ == "__main__":
    raise SystemExit(main())
