# -*- coding: utf-8 -*-
"""Single-solid-line side-unit contact rules."""
from geosciml4china.calibrate.gzbd import solid_side_contact_rule


def u(layer, q=False):
    return {"layer": layer, "quaternary": q}


def test_quaternary_side_wins_over_magmatic_side():
    assert solid_side_contact_rule([u("沉积", True)], [u("侵入")]) == \
        ("第四系界线", "第四系侧")
    assert solid_side_contact_rule([u("火山")], [u("变质", True)])[0] == "第四系界线"


def test_magmatic_side_and_both_strata_are_positive_rules():
    assert solid_side_contact_rule([u("侵入")], [u("沉积")]) == \
        ("侵入接触", "岩浆岩侧")
    assert solid_side_contact_rule([u("火山")], [u("变质")])[0] == "侵入接触"
    assert solid_side_contact_rule([u("侵入")], [u("火山")])[0] == "侵入接触"
    assert solid_side_contact_rule([u("沉积")], [u("变质")]) == \
        ("整合接触", "两侧均为地层")


def test_unknown_or_empty_sides_cannot_use_both_strata_rule():
    assert solid_side_contact_rule([u("?")], [u("沉积")]) == ("", "")
    assert solid_side_contact_rule([], [u("沉积")]) == ("", "")
    assert solid_side_contact_rule([u("沉积")], []) == ("", "")
