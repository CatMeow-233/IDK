from __future__ import annotations

import os
from pathlib import Path

import pytest

PROVIDER_VARIABLES = ("LEANC_API_KEY", "OPENAI_API_KEY", "LEANC_BASE_URL", "LEANC_MODEL")


@pytest.fixture(scope="module")
def environment_of_a_module_fixture() -> dict[str, str]:
    return dict(os.environ)


def test_module_fixtures_and_tests_each_get_a_private_home(environment_of_a_module_fixture, tmp_path_factory):
    homes = [Path(environment["LEANC_HOME"]) for environment in (environment_of_a_module_fixture, os.environ)]
    assert homes[0] != homes[1]
    for home in homes:
        assert home.is_relative_to(tmp_path_factory.getbasetemp()) and home.stat().st_mode & 0o077 == 0


def test_a_test_starts_with_an_empty_home():
    assert list(Path(os.environ["LEANC_HOME"]).iterdir()) == []


@pytest.mark.parametrize("variable", PROVIDER_VARIABLES)
def test_provider_settings_of_the_caller_reach_no_test(environment_of_a_module_fixture, variable):
    assert variable not in environment_of_a_module_fixture and variable not in os.environ
