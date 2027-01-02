from __future__ import annotations

from itertools import islice

import pytest
from pointer_parts_support import ASSERTED, NOT_FOLLOWED, READS_A_PART, READS_WHOLE_POINTERS, forms_that_read_a_part, watched

from leanc.backends.cbmc.library_models import pointer_parts_model

FORMS_OF_ONE_PROGRAM = 4

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")


@pytest.mark.parametrize("start", range(0, len(READS_A_PART), FORMS_OF_ONE_PROGRAM))
def test_every_pointer_that_was_written_in_part_is_found_where_it_is_read(tmp_path, start):
    forms = dict(islice(READS_A_PART.items(), start, start + FORMS_OF_ONE_PROGRAM))
    found, doubts = forms_that_read_a_part(tmp_path, forms)
    assert forms.keys() - found == set() and not doubts


@pytest.mark.parametrize("start", range(0, len(READS_WHOLE_POINTERS), FORMS_OF_ONE_PROGRAM))
def test_a_pointer_that_was_written_as_a_whole_is_read_without_a_word(tmp_path, start):
    found, doubts = forms_that_read_a_part(tmp_path, dict(islice(READS_WHOLE_POINTERS.items(), start, start + FORMS_OF_ONE_PROGRAM)))
    assert found == set() and not doubts


@pytest.mark.parametrize("name", NOT_FOLLOWED)
def test_a_record_that_is_not_followed_is_named(tmp_path, name):
    assert watched(tmp_path, NOT_FOLLOWED[name]).doubts


def test_the_model_holds_the_assertion_that_the_tests_replace():
    assert pointer_parts_model().count(ASSERTED) == 1
