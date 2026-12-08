"""Tests for ss_taxable_check. They read committed samples or build records in memory; no files are written."""
import io
import json
import os
import unittest
from fractions import Fraction

from ss_taxable_check.amounts import parse_amount, round_dollars, show
from ss_taxable_check.checks import Finding, check_record
from ss_taxable_check.cli import FOOTER, USAGE, main
from ss_taxable_check.records import InputError, parse_record, parse_records
from ss_taxable_check.worksheet import CAUSES, compute

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")


def raw(status="single", box5=5980, form=None, adj=0, stated=None, **extra):
    """A record as a JSON-ready dict; every Form 1040 line defaults to 0."""
    obj = {"tax_year": 2026, "filing_status": status, "box5_net": box5}
    lines = {"1z": 0, "2b": 0, "3b": 0, "4b": 0, "5b": 0, "7a": 0, "8": 0, "2a": 0}
    lines.update(form or {})
    obj["form_1040"] = lines
    obj["form_8815_filed"] = "schedule_b_line2" in extra
    obj["schedule_1_adjustments"] = adj
    if stated is not None:
        obj["stated"] = stated
    obj.update(extra)
    return obj


def rec(*args, **kwargs):
    return parse_record(raw(*args, **kwargs))


EX1 = dict(status="single", box5=5980, form={"5b": 18600, "1z": 9400, "2b": 990})
EX2 = dict(status="mfj", box5=5600, form={"5b": 15500, "1z": 14000, "2b": 250}, adj=1000)
EX3 = dict(status="mfj", box5=10000, form={"5b": 38000, "2b": 2300}, schedule_b_line2=2500)
EX4 = dict(status="mfs", box5=4000, form={"1z": 8000}, mfs_lived_with_spouse=True)
TIER1 = dict(status="single", box5=20000, form={"1z": 20000})
CAP = dict(status="single", box5=10000, form={"1z": 100000})


def load_error(obj) -> str:
    try:
        parse_records(json.dumps(obj).encode())
    except InputError as bad:
        return str(bad)
    raise AssertionError("no InputError")


def taxable(**kwargs) -> Fraction:
    return compute(rec(**kwargs)).taxable


def findings(**kwargs):
    return check_record(rec(**kwargs))


class AmountTests(unittest.TestCase):
    def test_integer_and_strings(self):
        self.assertEqual(parse_amount(5980), Fraction(5980))
        self.assertEqual(parse_amount("5980"), Fraction(5980))
        self.assertEqual(parse_amount("5980.5"), Fraction(11961, 2))
        self.assertEqual(parse_amount("-1000.25"), Fraction(-4001, 4))

    def test_rejected_values(self):
        for value in (True, 1.5, None, [], "1.234", "1,000", " 12", "+5", "1e3", "", ".5", "5."):
            self.assertIsNone(parse_amount(value), value)

    def test_non_ascii_digits_fail_closed(self):
        self.assertIsNone(parse_amount("\u0665\u0660"))

    def test_show(self):
        self.assertEqual(show(Fraction(2990)), "2990")
        self.assertEqual(show(Fraction(10165, 2)), "5082.5")
        self.assertEqual(show(Fraction(-1000)), "-1000")
        self.assertEqual(show(Fraction(17, 400)), "0.0425")
        self.assertEqual(show(Fraction(0)), "0")

    def test_round_dollars(self):
        self.assertEqual(round_dollars(Fraction(10165, 2)), 5083)
        self.assertEqual(round_dollars(Fraction("5082.49")), 5082)
        self.assertEqual(round_dollars(Fraction("-2.5")), -3)
        self.assertEqual(round_dollars(Fraction("-2.49")), -2)


class LoadTests(unittest.TestCase):
    def test_not_utf8(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b"\xff[]")
        self.assertEqual(str(caught.exception), "file is not UTF-8")

    def test_invalid_json(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b'[{"tax_year": 2026,')
        self.assertTrue(str(caught.exception).startswith("invalid JSON (line 1 column "))

    def test_float_rejected(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b'[{"box5_net": 5980.5}]')
        self.assertEqual(str(caught.exception),
                         "a float is not allowed (5980.5); write amounts as integers or strings")

    def test_integer_too_long(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b'[{"box5_net": ' + b"9" * 5000 + b"}]")
        self.assertEqual(str(caught.exception), "an integer has more than 15 digits")
        self.assertEqual(parse_amount(10 ** 15), None)
        self.assertEqual(parse_amount("9" * 16), None)
        self.assertEqual(parse_amount("-" + "9" * 15 + ".99"), Fraction("-999999999999999.99"))

    def test_nested_too_deeply(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b"[" * 100000)
        self.assertEqual(str(caught.exception), "JSON is nested too deeply")

    def test_depth_precheck_boundaries(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b"[" * 993 + b"]" * 993)
        self.assertEqual(str(caught.exception), "record 1: not an object")
        with self.assertRaises(InputError) as caught:
            parse_records(b"[" * 994 + b"]" * 994)
        self.assertEqual(str(caught.exception), "JSON is nested too deeply")
        quoted = (
            b'[{"tax_year":2026,"filing_status":"single","box5_net":"'
            + (b"[" * 2000)
            + b'\\"[]\\"'
            + b'","form_1040":{"1z":0,"2b":0,"3b":0,"4b":0,"5b":0,"7a":0,"8":0,"2a":0},'
            + b'"form_8815_filed":false,"schedule_1_adjustments":0}]'
        )
        with self.assertRaises(InputError) as caught:
            parse_records(quoted)
        self.assertEqual(
            str(caught.exception),
            'record 1: box5_net: amount must be an integer or a string like "1234" or "1234.56"',
        )

    def test_nan_rejected(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b'[{"box5_net": NaN}]')
        self.assertEqual(str(caught.exception), "NaN or Infinity is not allowed")

    def test_duplicate_key(self):
        with self.assertRaises(InputError) as caught:
            parse_records(b'[{"box5_net": 1, "box5_net": 2}]')
        self.assertEqual(str(caught.exception), 'duplicate key "box5_net"')

    def test_top_level_shape(self):
        for text in (b"[]", b"{}", b"3"):
            with self.assertRaises(InputError) as caught:
                parse_records(text)
            self.assertEqual(str(caught.exception), "top level must be a non-empty JSON array of records")

    def test_record_not_object(self):
        self.assertEqual(load_error([raw(), 3]), "record 2: not an object")

    def test_missing_top_key(self):
        for key in ("tax_year", "filing_status", "box5_net", "form_1040",
                    "form_8815_filed", "schedule_1_adjustments"):
            obj = raw()
            del obj[key]
            self.assertEqual(load_error([obj]), 'record 1: missing key "%s"' % key)

    def test_unknown_keys(self):
        self.assertEqual(load_error([raw(name="x")]), 'record 1: unknown key "name"')
        obj = raw()
        obj["form_1040"]["6b"] = 0
        self.assertEqual(load_error([obj]), 'record 1: form_1040: unknown key "6b"')
        self.assertEqual(load_error([raw(stated={"line9": 0})]), 'record 1: stated: unknown key "line9"')

    def test_form_1040_missing_line(self):
        obj = raw()
        del obj["form_1040"]["2a"]
        self.assertEqual(load_error([obj]), 'record 1: form_1040: missing key "2a"')

    def test_not_objects(self):
        obj = raw()
        obj["form_1040"] = []
        self.assertEqual(load_error([obj]), "record 1: form_1040 must be an object")
        self.assertEqual(load_error([raw(stated=[])]), "record 1: stated must be an object")

    def test_tax_year(self):
        for year in (2024, 2027, True, "2026"):
            obj = raw()
            obj["tax_year"] = year
            self.assertEqual(load_error([obj]), "record 1: tax_year must be 2025 or 2026")
        obj = raw()
        obj["tax_year"] = 2025
        self.assertEqual(parse_record(obj).tax_year, 2025)

    def test_filing_status(self):
        self.assertEqual(load_error([raw(status="joint")]),
                         "record 1: filing_status must be one of single, hoh, qss, mfj, mfs")

    def test_mfs_lived_with_spouse_rules(self):
        self.assertEqual(load_error([raw(status="mfs")]), 'record 1: missing key "mfs_lived_with_spouse"')
        self.assertEqual(load_error([raw(status="mfj", mfs_lived_with_spouse=True)]),
                         "record 1: mfs_lived_with_spouse is only allowed when filing_status is mfs")
        self.assertEqual(load_error([raw(status="mfs", mfs_lived_with_spouse=1)]),
                         "record 1: mfs_lived_with_spouse must be true or false")

    def test_form_8815_flag_must_be_bool(self):
        obj = raw()
        obj["form_8815_filed"] = "no"
        self.assertEqual(load_error([obj]), "record 1: form_8815_filed must be true or false")

    def test_box3_and_box4_together(self):
        self.assertEqual(load_error([raw(box3_gross=5000)]),
                         "record 1: box3_gross and box4_repaid must be given together")
        self.assertEqual(load_error([raw(box4_repaid=5000)]),
                         "record 1: box3_gross and box4_repaid must be given together")

    def test_schedule_b_rules(self):
        obj = raw()
        obj["form_8815_filed"] = True
        self.assertEqual(load_error([obj]),
                         "record 1: schedule_b_line2 is required when form_8815_filed is true")
        obj = raw(schedule_b_line2=100)
        obj["form_8815_filed"] = False
        self.assertEqual(load_error([obj]),
                         "record 1: schedule_b_line2 is only allowed when form_8815_filed is true")

    def test_amount_shape(self):
        self.assertEqual(load_error([raw(box5="5,980")]),
                         'record 1: box5_net: amount must be an integer or a string like "1234" or "1234.56"')
        self.assertEqual(load_error([raw(form={"1z": True})]),
                         'record 1: form_1040.1z: amount must be an integer or a string like "1234" or "1234.56"')

    def test_negative_amounts(self):
        self.assertEqual(load_error([raw(form={"1z": -1})]), "record 1: form_1040.1z: negative amount not allowed")
        self.assertEqual(load_error([raw(adj=-1)]), "record 1: schedule_1_adjustments: negative amount not allowed")
        self.assertEqual(load_error([raw(box3_gross=-1, box4_repaid=0)]),
                         "record 1: box3_gross: negative amount not allowed")
        record = rec(box5=-5, form={"7a": -3000, "8": "-12.50"}, stated={"line3": -3012})
        self.assertEqual(record.box5_net, -5)
        self.assertEqual(record.form_1040["7a"], -3000)
        self.assertEqual(record.form_1040["8"], Fraction("-12.5"))

    def test_line5_default_and_stated_default(self):
        record = rec()
        self.assertEqual(record.line5_exclusions, 0)
        self.assertEqual(record.stated, {})
        self.assertEqual(rec(line5_exclusions="10.10").line5_exclusions, Fraction("10.1"))


class WorksheetTests(unittest.TestCase):
    def test_example_1_every_line(self):
        sheet = compute(rec(**EX1))
        want = {1: 5980, 2: 2990, 3: 28990, 4: 0, 5: 0, 6: 31980, 7: 0, 8: 31980, 9: 25000, 10: 6980,
                11: 9000, 12: 0, 13: 6980, 14: 3490, 15: 2990, 16: 0, 17: 2990, 18: 5083, 19: 2990}
        self.assertEqual(sheet.lines, {k: Fraction(v) for k, v in want.items()})
        self.assertEqual((sheet.taxable, sheet.stop, sheet.mfs_spouse), (2990, 0, False))

    def test_example_2_stops_at_line_10(self):
        sheet = compute(rec(**EX2))
        self.assertEqual([sheet.lines[n] for n in (3, 6, 7, 8, 9)], [29750, 32550, 1000, 31550, 32000])
        self.assertEqual((sheet.stop, sheet.taxable), (10, 0))
        self.assertNotIn(10, sheet.lines)

    def test_example_3_savings_bonds(self):
        sheet = compute(rec(**EX3))
        want = {3: 40500, 6: 45500, 8: 45500, 10: 13500, 12: 1500, 13: 12000, 14: 6000,
                15: 5000, 16: 1275, 17: 6275, 18: 8500, 19: 6275}
        self.assertEqual({k: sheet.lines[k] for k in want}, want)

    def test_example_4_mfs_with_spouse(self):
        sheet = compute(rec(**EX4))
        self.assertEqual(sorted(sheet.lines), [1, 2, 3, 4, 5, 6, 7, 8, 17, 18, 19])
        self.assertEqual([sheet.lines[n] for n in (6, 8, 17, 18, 19)], [10000, 10000, 8500, 3400, 3400])
        self.assertTrue(sheet.mfs_spouse)

    def test_tier_1_only(self):
        sheet = compute(rec(**TIER1))
        self.assertEqual([sheet.lines[n] for n in (6, 10, 14, 19)], [30000, 5000, 2500, 2500])

    def test_cap(self):
        sheet = compute(rec(**CAP))
        want = {6: 105000, 10: 80000, 12: 71000, 13: 9000, 14: 4500, 15: 4500, 16: 60350,
                17: 64850, 18: 8500, 19: 8500}
        self.assertEqual({k: sheet.lines[k] for k in want}, want)

    def test_boundary(self):
        sheet = compute(rec(box5=10000, form={"1z": 20000}))
        self.assertEqual((sheet.lines[8], sheet.stop, sheet.taxable), (25000, 10, 0))
        sheet = compute(rec(box5=10000, form={"1z": 20002}))
        self.assertEqual((sheet.lines[10], sheet.lines[19]), (2, 1))

    def test_stop_at_line_8(self):
        sheet = compute(rec(box5=1000, form={"1z": 500}, adj=1000))
        self.assertEqual((sheet.stop, sheet.taxable), (8, 0))
        self.assertEqual(sorted(sheet.lines), [1, 2, 3, 4, 5, 6, 7])

    def test_repayment_stops_at_line_1(self):
        sheet = compute(rec(box5=-1000, box3_gross=5000, box4_repaid=6000))
        self.assertEqual((sheet.lines, sheet.stop, sheet.taxable), ({1: -1000}, 1, 0))

    def test_repayment_stops_even_with_positive_box_5(self):
        sheet = compute(rec(box5=100, box3_gross=5000, box4_repaid=6000))
        self.assertEqual((sheet.stop, sheet.taxable), (1, 0))

    def test_line_1_zero_stops(self):
        self.assertEqual(compute(rec(box5=0, form={"1z": 90000})).stop, 1)

    def test_single_base_statuses(self):
        for status in ("single", "hoh", "qss"):
            self.assertEqual(taxable(status=status, **{k: v for k, v in TIER1.items() if k != "status"}), 2500)
        apart = dict(TIER1, status="mfs", mfs_lived_with_spouse=False)
        self.assertEqual(compute(rec(**apart)).lines[9], 25000)
        self.assertEqual(taxable(**apart), 2500)
        self.assertEqual(taxable(**dict(TIER1, status="mfj")), 0)

    def test_cents_carried_exactly(self):
        sheet = compute(rec(box5="10000.01", form={"1z": 100000}))
        self.assertEqual(sheet.lines[2], Fraction("5000.005"))
        self.assertEqual(sheet.lines[18], Fraction("8500.0085"))
        self.assertEqual(sheet.taxable, Fraction("8500.0085"))

    def test_capital_loss_lowers_line_3(self):
        sheet = compute(rec(box5=10000, form={"1z": 30000, "7a": -3000, "8": "-500.50"}))
        self.assertEqual((sheet.lines[3], sheet.lines[8]), (Fraction("26499.5"), Fraction("31499.5")))

    def test_line_4_and_line_5_added(self):
        sheet = compute(rec(box5=10000, form={"1z": 20000, "2a": 1000}, line5_exclusions=500))
        self.assertEqual((sheet.lines[6], sheet.lines[10]), (26500, 1500))

    def test_causes(self):
        self.assertEqual(compute(rec(**EX3), "half-tier-only").taxable, 5000)
        self.assertEqual(compute(rec(**CAP), "cap-missing").taxable, 64850)
        self.assertEqual(compute(rec(**TIER1), "wrong-base-amount").taxable, 0)
        self.assertEqual(compute(rec(**EX4), "mfs-together-base-used").taxable, 0)
        sheet = compute(rec(**EX2), "adjustments-not-subtracted")
        self.assertEqual((sheet.lines[8], sheet.lines[15], sheet.taxable), (32550, 275, 275))
        self.assertEqual(compute(rec(**EX1), "half-benefits-not-added").taxable, 1995)
        sheet = compute(rec(**EX3), "savings-bond-interest-not-added-back")
        self.assertEqual((sheet.lines[3], sheet.taxable), (40300, 6105))
        self.assertEqual(len(CAUSES), 7)

    def test_unknown_cause(self):
        with self.assertRaises(ValueError):
            compute(rec(), "made-up")


class CheckTests(unittest.TestCase):
    def test_examples_clean(self):
        stated = {"line3": 28990, "line18": 5083, "line19": 2990, "form_1040_line_6b": 2990}
        self.assertEqual(findings(stated=stated, **EX1), [])
        self.assertEqual(findings(stated={"line8": 31550, "line19": 0}, **EX2), [])
        self.assertEqual(findings(stated={"line17": 8500, "form_1040_line_6b": 3400}, **EX4), [])

    def test_box_5_mismatch(self):
        found = findings(box5=5000, box3_gross=6000, box4_repaid=500)
        self.assertEqual(found, [Finding("inputs", "error", "box 5 5000 is not box 3 6000 minus box 4 500 (5500)")])

    def test_schedule_b_below_2b(self):
        found = findings(box5=1000, form={"2b": 300}, schedule_b_line2=200)
        self.assertEqual(found, [Finding("inputs", "warning", "Schedule B line 2 200 is less than Form 1040 line 2b 300")])

    def test_repayment(self):
        found = findings(box5=-1000, box3_gross=5000, box4_repaid=6000, stated={"form_1040_line_6b": 500, "line19": 0})
        self.assertEqual(found, [
            Finding("inputs", "info", "box 4 repayments 6000 are more than box 3 gross benefits 5000: "
                    "none of the benefits are taxable"),
            Finding("inputs", "error", "Form 1040 line 6b stated 500, recomputed 0"),
        ])

    def test_line_1_zero_or_less(self):
        found = findings(box5=0, stated={"line6": 100})
        self.assertEqual(found, [
            Finding("inputs", "info", "line 1 is 0 (zero or less): none of the benefits are taxable"),
            Finding("inputs", "warning", "line 6 stated 100 but line 6 is not used (none of the benefits are taxable)"),
        ])

    def test_mfs_apart(self):
        found = findings(status="mfs", mfs_lived_with_spouse=False, box5=1000)
        self.assertEqual(found, [Finding("mfs-with-spouse", "info",
                                         "married filing separately and lived apart all year: single base "
                                         "amounts used; check the box on Form 1040 line 6d")])

    def test_rounded_to_whole_dollars(self):
        found = findings(box5="10000.01", form={"1z": 100000}, stated={"line18": 8500})
        self.assertEqual(found, [Finding("tiers", "info", "line 18 stated 8500, recomputed 8500.0085 (rounded to whole dollars)")])

    def test_rounding_needs_whole_dollars(self):
        found = findings(box5="10000.01", form={"1z": 100000}, stated={"line18": "8500.01"})
        self.assertEqual(found[0], Finding("tiers", "error", "line 18 stated 8500.01, recomputed 8500.0085"))

    def test_rounding_half_up(self):
        found = findings(box5=5981, form={"1z": 100000}, stated={"line18": 5084, "line19": 5083})
        self.assertEqual(found[0], Finding("tiers", "info", "line 18 stated 5084, recomputed 5083.85 (rounded to whole dollars)"))
        self.assertEqual(found[1], Finding("tiers", "error", "line 19 stated 5083, recomputed 5083.85"))

    def test_line_3_error_uses_inputs(self):
        found = findings(stated={"line3": 40300}, **EX3)
        self.assertEqual(found, [
            Finding("inputs", "error", "line 3 stated 40300, recomputed 40500"),
            Finding("diagnose", "info", "line 3 stated 40300 is reproduced by cause=savings-bond-interest-not-added-back"),
        ])

    def test_savings_bond_cause_on_6b(self):
        found = findings(stated={"form_1040_line_6b": 6105}, **EX3)
        self.assertEqual(found[1].message, "Form 1040 line 6b stated 6105 is reproduced by cause=savings-bond-interest-not-added-back")

    def test_half_tier_only(self):
        found = findings(stated={"line19": 5000}, **EX3)
        self.assertEqual(found[1].message, "line 19 stated 5000 is reproduced by cause=half-tier-only")

    def test_cap_missing(self):
        found = findings(stated={"line19": 64850}, **CAP)
        self.assertEqual(found, [
            Finding("tiers", "error", "line 19 stated 64850, recomputed 8500"),
            Finding("diagnose", "info", "line 19 stated 64850 is reproduced by cause=cap-missing"),
        ])

    def test_wrong_base_amount(self):
        found = findings(stated={"form_1040_line_6b": 0}, **TIER1)
        self.assertEqual(found[1].message, "Form 1040 line 6b stated 0 is reproduced by cause=wrong-base-amount")

    def test_mfs_together_base_used(self):
        found = findings(stated={"form_1040_line_6b": 0}, **EX4)
        self.assertEqual(found, [
            Finding("mfs-with-spouse", "error", "Form 1040 line 6b stated 0, recomputed 3400"),
            Finding("diagnose", "info", "Form 1040 line 6b stated 0 is reproduced by cause=mfs-together-base-used"),
        ])

    def test_adjustments_not_subtracted(self):
        found = findings(stated={"form_1040_line_6b": 275}, **EX2)
        self.assertEqual(found[1].message, "Form 1040 line 6b stated 275 is reproduced by cause=adjustments-not-subtracted")

    def test_half_benefits_not_added(self):
        found = findings(stated={"line6": 28990, "line19": 1995}, **EX1)
        self.assertEqual([f.message for f in found if f.check == "diagnose"], [
            "line 6 stated 28990 is reproduced by cause=half-benefits-not-added",
            "line 19 stated 1995 is reproduced by cause=half-benefits-not-added",
        ])

    def test_cause_matches_rounded_value(self):
        found = findings(box5=5980, form={"5b": 18600, "1z": 9401, "2b": 990}, stated={"line19": 1996})
        self.assertEqual(found[1].message, "line 19 stated 1996 is reproduced by cause=half-benefits-not-added")

    def test_no_listed_cause(self):
        found = findings(stated={"line19": 1000}, **EX1)
        self.assertEqual(found[1], Finding("diagnose", "info", "line 19 stated 1000: no listed cause reproduces it"))

    def test_unused_lines_after_stop(self):
        found = findings(stated={"line10": 550, "line12": 0, "line19": 0}, **EX2)
        self.assertEqual(found, [Finding("tiers", "warning",
                                         "line 10 stated 550 but line 10 is not used (line 9 is not less than line 8)")])
        found = findings(box5=1000, form={"1z": 500}, adj=1000, stated={"line8": 1})
        self.assertEqual(found, [Finding("tiers", "warning",
                                         "line 8 stated 1 but line 8 is not used (line 7 is not less than line 6)")])

    def test_unused_lines_mfs_with_spouse(self):
        found = findings(stated={"line10": 0, "line15": 2000}, **EX4)
        self.assertEqual(found, [Finding("mfs-with-spouse", "warning",
                                         "line 15 stated 2000 but line 15 is not used (lines 9 to 16 are skipped "
                                         "when married filing separately and living with the spouse)")])

    def test_mfs_with_spouse_stop_at_line_8(self):
        found = findings(status="mfs", mfs_lived_with_spouse=True, box5=1000, adj=600,
                         stated={"line17": 5, "form_1040_line_6b": 1})
        self.assertEqual(found, [
            Finding("mfs-with-spouse", "warning",
                    "line 17 stated 5 but line 17 is not used (line 7 is not less than line 6)"),
            Finding("mfs-with-spouse", "error", "Form 1040 line 6b stated 1, recomputed 0"),
            Finding("diagnose", "info", "Form 1040 line 6b stated 1: no listed cause reproduces it"),
        ])

    def test_every_stated_key_compared(self):
        stated = {"line3": 1, "line6": 1, "line8": 1, "line10": 1, "line12": 1, "line13": 1, "line14": 1,
                  "line15": 1, "line16": 1, "line17": 1, "line18": 1, "line19": 1, "form_1040_line_6b": 1}
        found = findings(stated=stated, **EX1)
        errors = [f.message.split(" stated")[0] for f in found if f.severity == "error"]
        self.assertEqual(errors, ["line 3", "line 6", "line 8", "line 10", "line 12", "line 13", "line 14",
                                  "line 15", "line 16", "line 17", "line 18", "line 19", "Form 1040 line 6b"])


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out, err)
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> str:
    return os.path.join(SAMPLES, name)


def expected(name: str, path: str) -> str:
    with open(sample(name), encoding="utf-8") as handle:
        return handle.read().replace("samples/" + os.path.basename(path), path)


class CliTests(unittest.TestCase):
    def test_usage(self):
        for argv in ((), ("--json", sample("valid.json")), ("-",)):
            self.assertEqual(run(*argv), (2, "", USAGE + "\n"))

    def test_cannot_read(self):
        path = sample("missing.json")
        self.assertEqual(run(path), (2, "", "error: %s: cannot read file\n" % path))

    def test_bad_samples_exit_2(self):
        for name, text in (("not-json.json", "invalid JSON (line 2 column 1)"),
                           ("float.json", "a float is not allowed (5980.5); write amounts as integers or strings"),
                           ("missing-key.json", 'record 1: form_1040: missing key "2a"'),
                           ("joint-lived.json", "record 1: mfs_lived_with_spouse is only allowed when filing_status is mfs")):
            path = sample(os.path.join("bad", name))
            self.assertEqual(run(path), (2, "", "error: %s: %s\n" % (path, text)))

    def test_load_failure_prints_nothing(self):
        bad = sample(os.path.join("bad", "float.json"))
        code, out, err = run(sample("valid.json"), bad)
        self.assertEqual((code, out), (2, ""))

    def test_valid_sample(self):
        path = sample("valid.json")
        code, out, err = run(path)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, expected("valid.expected", path))
        self.assertTrue(out.endswith(FOOTER + "\n"))

    def test_fail_sample(self):
        path = sample("fail.json")
        code, out, err = run(path)
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(out, expected("fail.expected", path))

    def test_two_files_total(self):
        code, out, err = run(sample("valid.json"), sample("fail.json"))
        self.assertEqual(code, 1)
        self.assertIn("total: records=14 error=12 warning=0 info=11\n", out)


if __name__ == "__main__":
    unittest.main()
