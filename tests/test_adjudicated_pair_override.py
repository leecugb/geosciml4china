"""Adjudicated a-b/a-b-a member schema and authority boundaries."""
import pytest

from geosciml4china.calibrate.auxchain import (
    pair_override_aux_ids, pair_override_member_ids)


def test_pair_override_accepts_single_a_and_two_a_members():
    assert pair_override_aux_ids({"a": 1714}) == [1714]
    assert pair_override_aux_ids({"a": [1012, 1013]}) == [1012, 1013]
    assert pair_override_member_ids({"a": [1012, 1013], "b": 1009}) == {1009, 1012, 1013}


def test_pair_override_rejects_missing_or_oversized_groups():
    with pytest.raises((TypeError, ValueError)):
        pair_override_aux_ids({})
    with pytest.raises(ValueError):
        pair_override_aux_ids({"a": [1, 2, 3]})
