import re
from fractions import Fraction
from typing import Optional


def parse_amount(value: object) -> Optional[Fraction]:
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) < 10**15:
        return Fraction(value)
    if isinstance(value, str) and re.fullmatch(r'-?[0-9]{1,15}(?:\.[0-9]{1,2})?', value):
        return Fraction(value)
    return None


def show(value: Fraction) -> str:
    sign = '-' if value < 0 else ''
    value = abs(value)
    whole, remainder = divmod(value.numerator, value.denominator)
    if not remainder:
        return sign + str(whole)
    digits = []
    while remainder:
        digit, remainder = divmod(remainder * 10, value.denominator)
        digits.append(str(digit))
    return sign + str(whole) + '.' + ''.join(digits)


def round_dollars(value: Fraction) -> Fraction:
    rounded = (abs(value) + Fraction(1, 2)).numerator // (abs(value) + Fraction(1, 2)).denominator
    return Fraction(-rounded if value < 0 else rounded)
