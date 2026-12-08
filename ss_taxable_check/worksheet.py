from fractions import Fraction
from typing import Dict, NamedTuple
from .records import Record

CAUSES = ('half-tier-only', 'cap-missing', 'wrong-base-amount', 'mfs-together-base-used', 'adjustments-not-subtracted', 'half-benefits-not-added', 'savings-bond-interest-not-added-back')


class Worksheet(NamedTuple):
    lines: Dict[int, Fraction]
    taxable: Fraction
    stop: int
    mfs_spouse: bool


def compute(record: Record, cause: str = '') -> Worksheet:
    if cause and cause not in CAUSES:
        raise ValueError('unknown cause: ' + cause)
    lines = {1: record.box5_net}
    zero = Fraction(0)
    if (record.box3_gross is not None and record.box4_repaid > record.box3_gross) or lines[1] <= 0:
        return Worksheet(lines, zero, 1, False)
    lines[2] = lines[1] * Fraction(1, 2)
    lines[3] = sum((record.form_1040[k] for k in ('1z', '2b', '3b', '4b', '5b', '7a', '8')), zero)
    if record.form_8815_filed and cause != 'savings-bond-interest-not-added-back':
        lines[3] += record.schedule_b_line2 - record.form_1040['2b']
    lines[4] = record.form_1040['2a']
    lines[5] = record.line5_exclusions
    lines[6] = lines[3] + lines[4] + lines[5] + (zero if cause == 'half-benefits-not-added' else lines[2])
    lines[7] = zero if cause == 'adjustments-not-subtracted' else record.schedule_1_adjustments
    spouse = record.filing_status == 'mfs' and bool(record.mfs_lived_with_spouse) and cause != 'mfs-together-base-used'
    if lines[7] >= lines[6]:
        return Worksheet(lines, zero, 8, spouse)
    lines[8] = lines[6] - lines[7]
    if spouse:
        lines[17] = lines[8] * Fraction(85, 100)
    else:
        joint = record.filing_status == 'mfj'
        if cause == 'wrong-base-amount':
            joint = not joint
        lines[9] = Fraction(32000 if joint else 25000)
        if lines[9] >= lines[8]:
            return Worksheet(lines, zero, 10, False)
        lines[10] = lines[8] - lines[9]
        lines[11] = Fraction(12000 if joint else 9000)
        lines[12] = max(zero, lines[10] - lines[11])
        lines[13] = min(lines[10], lines[11])
        lines[14] = lines[13] * Fraction(1, 2)
        lines[15] = min(lines[2], lines[14])
        lines[16] = zero if cause == 'half-tier-only' else lines[12] * Fraction(85, 100)
        lines[17] = lines[15] + lines[16]
    lines[18] = lines[1] * Fraction(85, 100)
    lines[19] = lines[17] if cause == 'cap-missing' else min(lines[17], lines[18])
    return Worksheet(lines, lines[19], 0, spouse)
