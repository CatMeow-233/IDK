from __future__ import annotations

import shutil
import stat
import tempfile
from pathlib import Path

import pytest

from leanc.backends.cbmc import block_size_search, implicit_int, known_zeros, loop_bounds, native_paths, second_solver
from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.sanitizer.plan import find_llvm_symbolizer
from leanc.foundation.sandbox import detect_sandbox
from leanc.toolchain.dwarfdump import dwarfdump_problem, find_llvm_dwarfdump
from leanc.toolchain.framac import MIN_FRAMAC_MAJOR, find_framac, framac_version_key
from leanc.toolchain.tools import find_cbmc, find_clang, tool_version

CPUINFO = Path("/proc/cpuinfo")
AVX2_CPU_FLAG = " avx2"
REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = REPO_ROOT / "examples"
SILENT_GCC = "#!/bin/sh\nexit 0\n"
FRAMA_C_FIXTURE = "needs_framac"
NO_SHORTER_LIMIT_S = 3600.0
SHORT_LIMITS = {
    block_size_search: ("FIRST_TRY_S", "QUICK_SEARCH_S", "SEARCH_S", "LISTED_TRY_S"), known_zeros: ("LISTING_S",), cbmc_gate: ("UNREACHED_CODE_MIN_TIMEOUT_S",),
    loop_bounds: ("FIRST_LOOK_S",), second_solver: ("PATIENCE_S",), native_paths: ("LEAST_TIMEOUT_S", "LEAST_SHARE_S"),
}
PROVIDER_VARIABLES = ("LEANC_API_KEY", "OPENAI_API_KEY", "LEANC_BASE_URL", "LEANC_MODEL")


def pytest_collection_modifyitems(items):
    for item in items:
        if FRAMA_C_FIXTURE in item.fixturenames:
            item.add_marker(pytest.mark.alone)


def _start_in_a_new_home(patch: pytest.MonkeyPatch, homes: Path) -> Path:
    home = tempfile.mkdtemp(dir=homes)
    patch.setenv("LEANC_HOME", home)
    for var in PROVIDER_VARIABLES:
        patch.delenv(var, raising=False)
    return Path(home)


@pytest.fixture(scope="session", autouse=True)
def _leanc_homes(tmp_path_factory):
    homes = tmp_path_factory.mktemp("leanc_homes")
    with pytest.MonkeyPatch.context() as patch:
        _start_in_a_new_home(patch, homes)
        yield homes


@pytest.fixture(autouse=True)
def _isolated_leanc_home(_leanc_homes, monkeypatch):
    return _start_in_a_new_home(monkeypatch, _leanc_homes)


def _skip_unless(cond: bool, why: str):
    if not cond:
        pytest.skip(why)


@pytest.fixture
def needs_clang():
    _skip_unless(find_clang() is not None, "clang not installed")


@pytest.fixture
def no_cbmc_run_ends_early_on_a_busy_machine(monkeypatch):
    for module, names in SHORT_LIMITS.items():
        for name in names:
            monkeypatch.setattr(module, name, NO_SHORTER_LIMIT_S)


@pytest.fixture
def needs_cbmc(no_cbmc_run_ends_early_on_a_busy_machine):
    _skip_unless(find_cbmc() is not None, "cbmc not installed")


@pytest.fixture
def needs_git():
    _skip_unless(shutil.which("git") is not None, "git not installed")


@pytest.fixture
def needs_symbolizer(needs_clang):
    clang = find_clang()
    version = tool_version(clang) if clang else None
    _skip_unless(
        find_llvm_symbolizer(clang, version, sandbox_active=detect_sandbox("auto").active) is not None,
        "llvm-symbolizer not installed",
    )


@pytest.fixture
def needs_dwarfdump(needs_clang):
    clang = find_clang()
    version = tool_version(clang) if clang else None
    dwarfdump = find_llvm_dwarfdump(clang, version)
    problem = dwarfdump_problem(dwarfdump, tool_version(dwarfdump) if dwarfdump else None, version)
    _skip_unless(problem is None, "llvm-dwarfdump of the compiler's LLVM release not installed")


@pytest.fixture
def needs_layout_tools(needs_cbmc, needs_dwarfdump):
    return None


@pytest.fixture
def needs_bwrap():
    _skip_unless(detect_sandbox("auto").active, "functional bwrap sandbox not available")


def _usable_framac() -> bool:
    fc = find_framac()
    return fc is not None and framac_version_key(tool_version(fc.real, "-version"))[0] >= MIN_FRAMAC_MAJOR


@pytest.fixture
def needs_framac():
    _skip_unless(_usable_framac(), f"Frama-C >= {MIN_FRAMAC_MAJOR} with WP not installed (set LEANC_FRAMAC)")


@pytest.fixture
def needs_avx2():
    has_avx2 = CPUINFO.is_file() and AVX2_CPU_FLAG in CPUINFO.read_text()
    _skip_unless(has_avx2, "CPU without AVX2: the sanitizer gate would execute AVX2 instructions")


@pytest.fixture
def needs_toolchain(needs_clang, needs_cbmc, needs_bwrap):
    return None


@pytest.fixture
def example_copy(tmp_path):
    def _copy(name: str) -> Path:
        src = EXAMPLES / name
        dst = tmp_path / name
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".leanc"))
        return dst

    return _copy


@pytest.fixture
def silent_gcc(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("silent_gcc") / "gcc"
    path.write_text(SILENT_GCC)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: str(path))
    return str(path)
