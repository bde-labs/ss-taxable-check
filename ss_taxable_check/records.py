import json
import sys
from fractions import Fraction
from typing import Any, Dict, List, NamedTuple, Optional
from .amounts import parse_amount


class InputError(Exception):
    pass


class Record(NamedTuple):
    tax_year: int
    filing_status: str
    mfs_lived_with_spouse: Optional[bool]
    box3_gross: Optional[Fraction]
    box4_repaid: Optional[Fraction]
    box5_net: Fraction
    form_1040: Dict[str, Fraction]
    form_8815_filed: bool
    schedule_b_line2: Optional[Fraction]
    line5_exclusions: Fraction
    schedule_1_adjustments: Fraction
    stated: Dict[str, Fraction]


# Python 3.9 and 3.11 spend Python frames inside json.loads.
# The budget keeps depth 993 parsed from a script and from unittest.
# Python 3.12 parses in C. Depth above 993 is rejected before json.loads.
PY39_RECURSION_BUDGET = 995
MAX_JSON_DEPTH = 993

FORM = ('1z', '2b', '3b', '4b', '5b', '7a', '8', '2a')
STATED = ('line3', 'line6', 'line8', 'line10', 'line12', 'line13', 'line14', 'line15', 'line16', 'line17', 'line18', 'line19', 'form_1040_line_6b')
REQUIRED = ('tax_year', 'filing_status', 'box5_net', 'form_1040', 'form_8815_filed', 'schedule_1_adjustments')
ALLOWED = REQUIRED + ('mfs_lived_with_spouse', 'box3_gross', 'box4_repaid', 'schedule_b_line2', 'line5_exclusions', 'stated')


def amount(value: object, name: str) -> Fraction:
    result = parse_amount(value)
    if result is None:
        raise InputError(name + ': amount must be an integer or a string like "1234" or "1234.56"')
    if result < 0 and name not in ('box5_net', 'form_1040.7a', 'form_1040.8') and not name.startswith('stated.'):
        raise InputError(name + ': negative amount not allowed')
    return result


def unknown(obj: dict, allowed: tuple, prefix: str = '') -> None:
    for key in obj:
        if key not in allowed:
            raise InputError(prefix + 'unknown key ' + json.dumps(key))


def parse_record(obj: object) -> Record:
    if not isinstance(obj, dict):
        raise InputError('not an object')
    unknown(obj, ALLOWED)
    for key in REQUIRED:
        if key not in obj:
            raise InputError('missing key ' + json.dumps(key))
    year = obj['tax_year']
    if isinstance(year, bool) or not isinstance(year, int) or year not in (2025, 2026):
        raise InputError('tax_year must be 2025 or 2026')
    status = obj['filing_status']
    if status not in ('single', 'hoh', 'qss', 'mfj', 'mfs'):
        raise InputError('filing_status must be one of single, hoh, qss, mfj, mfs')
    lived = obj.get('mfs_lived_with_spouse')
    if status == 'mfs':
        if 'mfs_lived_with_spouse' not in obj:
            raise InputError('missing key "mfs_lived_with_spouse"')
        if not isinstance(lived, bool):
            raise InputError('mfs_lived_with_spouse must be true or false')
    elif 'mfs_lived_with_spouse' in obj:
        raise InputError('mfs_lived_with_spouse is only allowed when filing_status is mfs')
    if ('box3_gross' in obj) != ('box4_repaid' in obj):
        raise InputError('box3_gross and box4_repaid must be given together')
    b3 = amount(obj['box3_gross'], 'box3_gross') if 'box3_gross' in obj else None
    b4 = amount(obj['box4_repaid'], 'box4_repaid') if 'box4_repaid' in obj else None
    b5 = amount(obj['box5_net'], 'box5_net')
    form = obj['form_1040']
    if not isinstance(form, dict):
        raise InputError('form_1040 must be an object')
    unknown(form, FORM, 'form_1040: ')
    parsed_form = {}
    for key in FORM:
        if key not in form:
            raise InputError('form_1040: missing key ' + json.dumps(key))
        parsed_form[key] = amount(form[key], 'form_1040.' + key)
    filed = obj['form_8815_filed']
    if not isinstance(filed, bool):
        raise InputError('form_8815_filed must be true or false')
    if filed and 'schedule_b_line2' not in obj:
        raise InputError('schedule_b_line2 is required when form_8815_filed is true')
    if not filed and 'schedule_b_line2' in obj:
        raise InputError('schedule_b_line2 is only allowed when form_8815_filed is true')
    schedule = amount(obj['schedule_b_line2'], 'schedule_b_line2') if filed else None
    exclusions = amount(obj.get('line5_exclusions', 0), 'line5_exclusions')
    adjustments = amount(obj['schedule_1_adjustments'], 'schedule_1_adjustments')
    stated = obj.get('stated', {})
    if not isinstance(stated, dict):
        raise InputError('stated must be an object')
    unknown(stated, STATED, 'stated: ')
    parsed_stated = {key: amount(stated[key], 'stated.' + key) for key in STATED if key in stated}
    return Record(year, status, lived, b3, b4, b5, parsed_form, filed, schedule, exclusions, adjustments, parsed_stated)


def _container_depth(text: str) -> int:
    depth = 0
    max_depth = 0
    quoted = False
    escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
        elif char in '[{':
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif char in ']}' and depth:
            depth -= 1
    return max_depth


def _used_frames() -> int:
    # Lowest recursion limit this stack accepts. This does not recurse.
    old = sys.getrecursionlimit()
    lo = 1
    hi = old
    try:
        while lo < hi:
            mid = (lo + hi) // 2
            try:
                sys.setrecursionlimit(mid)
            except RecursionError:
                lo = mid + 1
                continue
            hi = mid
        return lo
    finally:
        sys.setrecursionlimit(old)


def _loads(text: str, parse_float: Any, parse_int: Any, constant: Any, pairs: Any) -> Any:
    old = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(_used_frames() + PY39_RECURSION_BUDGET - 1)
        return json.loads(
            text,
            parse_float=parse_float,
            parse_int=parse_int,
            parse_constant=constant,
            object_pairs_hook=pairs,
        )
    finally:
        sys.setrecursionlimit(old)


def parse_records(data: bytes) -> List[Record]:
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise InputError('file is not UTF-8')
    if _container_depth(text) > MAX_JSON_DEPTH:
        raise InputError('JSON is nested too deeply')
    def parse_float(token: str) -> None:
        raise InputError('a float is not allowed (%s); write amounts as integers or strings' % token)
    def parse_int(token: str) -> int:
        if len(token.lstrip('-')) > 15:
            raise InputError('an integer has more than 15 digits')
        return int(token)
    def constant(token: str) -> None:
        raise InputError('NaN or Infinity is not allowed')
    def pairs(items: list) -> dict:
        result = {}
        for key, value in items:
            if key in result:
                raise InputError('duplicate key ' + json.dumps(key))
            result[key] = value
        return result
    try:
        obj = _loads(text, parse_float, parse_int, constant, pairs)
    except json.JSONDecodeError as exc:
        raise InputError('invalid JSON (line %d column %d)' % (exc.lineno, exc.colno))
    except RecursionError:
        raise InputError('JSON is nested too deeply')
    if not isinstance(obj, list) or not obj:
        raise InputError('top level must be a non-empty JSON array of records')
    records = []
    for index, item in enumerate(obj, 1):
        try:
            records.append(parse_record(item))
        except InputError as exc:
            raise InputError('record %d: %s' % (index, exc))
    return records
