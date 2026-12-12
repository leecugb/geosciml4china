# -*- coding: utf-8 -*-
"""Out-of-band spatial-fallback combinations are weak, never full-strength votes."""
from geosciml4china.calibrate.gzeeb import triplet_aux_vote_weights_by_segment


def test_outband_combination_has_weak_vote_weight():
    row = {"fault_id": "F009", "a1281": "260", "a1894": "259", "segs": "88",
           "gzeeb_check": "带外a弱组合降信", "src": "spatial_nearest_outband_ext"}
    assert triplet_aux_vote_weights_by_segment([row]) == {88: 1.0}


def test_outband_flag_does_not_reduce_other_strong_combinations():
    weak = {"fault_id": "F009", "a1281": "260", "a1894": "259", "segs": "88",
            "gzeeb_check": "带外a弱组合降信"}
    strong = {"fault_id": "F009", "a1281": "62/63", "a1894": "65", "segs": "68",
              "gzeeb_check": ""}
    assert triplet_aux_vote_weights_by_segment([weak, strong]) == {88: 1.0, 68: 2.0}
