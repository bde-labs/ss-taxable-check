from fractions import Fraction
from typing import List, NamedTuple, Optional
from .amounts import show, round_dollars
from .records import Record, STATED
from .worksheet import CAUSES, Worksheet, compute

SEVERITIES = ('error', 'warning', 'info')


class Finding(NamedTuple):
    check: str
    severity: str
    message: str


def value_for(sheet: Worksheet, key: str) -> Optional[Fraction]:
    if key in ('line19', 'form_1040_line_6b'):
        return sheet.taxable
    return sheet.lines.get(int(key[4:]))


def matches(stated: Fraction, value: Fraction) -> bool:
    return stated == value or (stated.denominator == 1 and stated == round_dollars(value))


def check_record(record: Record) -> List[Finding]:
    result = []
    sheet = compute(record)
    b3, b4, b5 = record.box3_gross, record.box4_repaid, record.box5_net
    if b3 is not None and b4 is not None and b5 != b3 - b4:
        result.append(Finding('inputs', 'error', 'box 5 %s is not box 3 %s minus box 4 %s (%s)' % (show(b5), show(b3), show(b4), show(b3-b4))))
    if record.form_8815_filed and record.schedule_b_line2 < record.form_1040['2b']:
        result.append(Finding('inputs', 'warning', 'Schedule B line 2 %s is less than Form 1040 line 2b %s' % (show(record.schedule_b_line2), show(record.form_1040['2b']))))
    if sheet.stop == 1:
        if b3 is not None and b4 > b3:
            message = 'box 4 repayments %s are more than box 3 gross benefits %s: none of the benefits are taxable' % (show(b4), show(b3))
        else:
            message = 'line 1 is %s (zero or less): none of the benefits are taxable' % show(b5)
        result.append(Finding('inputs', 'info', message))
    if record.filing_status == 'mfs' and not record.mfs_lived_with_spouse:
        result.append(Finding('mfs-with-spouse', 'info', 'married filing separately and lived apart all year: single base amounts used; check the box on Form 1040 line 6d'))
    reasons = {1: 'none of the benefits are taxable', 8: 'line 7 is not less than line 6', 10: 'line 9 is not less than line 8', 0: 'lines 9 to 16 are skipped when married filing separately and living with the spouse'}
    for key in STATED:
        if key not in record.stated:
            continue
        stated = record.stated[key]
        name = 'Form 1040 line 6b' if key == 'form_1040_line_6b' else 'line ' + key[4:]
        check = 'inputs' if key == 'line3' or sheet.stop == 1 else 'mfs-with-spouse' if sheet.mfs_spouse else 'tiers'
        value = value_for(sheet, key)
        if value is None:
            if stated != 0:
                result.append(Finding(check, 'warning', '%s stated %s but %s is not used (%s)' % (name, show(stated), name, reasons[sheet.stop])))
        elif stated != value:
            message = '%s stated %s, recomputed %s' % (name, show(stated), show(value))
            if matches(stated, value):
                result.append(Finding(check, 'info', message + ' (rounded to whole dollars)'))
            else:
                result.append(Finding(check, 'error', message))
                if sheet.stop != 1:
                    diagnosis = None
                    for cause in CAUSES:
                        candidate = value_for(compute(record, cause), key)
                        if candidate is not None and matches(stated, candidate):
                            diagnosis = cause
                            break
                    message = '%s stated %s' % (name, show(stated))
                    message += ' is reproduced by cause=' + diagnosis if diagnosis else ': no listed cause reproduces it'
                    result.append(Finding('diagnose', 'info', message))
    return result


def lines_text(sheet: Worksheet) -> str:
    text = 'lines: ' + ' '.join('%d=%s' % (n, show(value)) for n, value in sorted(sheet.lines.items()))
    if sheet.stop:
        text += ' stop=line%d' % sheet.stop
    return text + ' taxable=' + show(sheet.taxable)
