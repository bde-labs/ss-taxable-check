import sys
from typing import List, Optional, TextIO
from .checks import SEVERITIES, check_record, lines_text
from .records import InputError, parse_records
from .worksheet import compute

USAGE = 'usage: python3 -B -m ss_taxable_check FILE...'
FOOTER = 'not tax advice; not checked: lump-sum election, railroad tier 2, IRA deduction worksheets, taxes on benefits of non-residents'


def main(argv: List[str], stdout: Optional[TextIO] = None, stderr: Optional[TextIO] = None) -> int:
    if stdout is None:
        stdout = sys.stdout
    if stderr is None:
        stderr = sys.stderr
    if not argv or any(arg.startswith('-') for arg in argv):
        print(USAGE, file=stderr)
        return 2
    files = []
    for path in argv:
        try:
            with open(path, 'rb') as handle:
                records = parse_records(handle.read())
        except OSError:
            print('error: %s: cannot read file' % path, file=stderr)
            return 2
        except InputError as exc:
            print('error: %s: %s' % (path, exc), file=stderr)
            return 2
        files.append((path, records))
    counts = {severity: 0 for severity in SEVERITIES}
    total = 0
    for path, records in files:
        for index, record in enumerate(records, 1):
            total += 1
            prefix = '%s[%d]' % (path, index)
            for finding in check_record(record):
                counts[finding.severity] += 1
                print('%s %s %s: %s' % (prefix, finding.check, finding.severity, finding.message), file=stdout)
            print('%s %s' % (prefix, lines_text(compute(record))), file=stdout)
    print('total: records=%d error=%d warning=%d info=%d' % (total, counts['error'], counts['warning'], counts['info']), file=stdout)
    print(FOOTER, file=stdout)
    return 1 if counts['error'] else 0
