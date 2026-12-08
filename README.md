# ss-taxable-check

Find the exact worksheet line where a spreadsheet, tax program or chat answer got taxable Social Security benefits wrong.

[![Checks](https://github.com/bde-labs/ss-taxable-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/ss-taxable-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/ss-taxable-check ss-taxable-check path/to/worksheet.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/ss-taxable-check
ss-taxable-check path/to/worksheet.json

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/ss-taxable-check.git && cd ss-taxable-check
python3 -B -m ss_taxable_check samples/valid.json
python3 -B -m ss_taxable_check samples/fail.json
bash check
```

Output of `python3 -B -m ss_taxable_check samples/fail.json` (exit code 1):

```text
samples/fail.json[1] inputs error: box 5 5000 is not box 3 6000 minus box 4 500 (5500)
samples/fail.json[1] lines: 1=5000 2=2500 3=1000 4=0 5=0 6=3500 7=0 8=3500 9=25000 stop=line10 taxable=0
samples/fail.json[2] inputs error: line 3 stated 40300, recomputed 40500
samples/fail.json[2] diagnose info: line 3 stated 40300 is reproduced by cause=savings-bond-interest-not-added-back
samples/fail.json[2] tiers error: Form 1040 line 6b stated 6105, recomputed 6275
samples/fail.json[2] diagnose info: Form 1040 line 6b stated 6105 is reproduced by cause=savings-bond-interest-not-added-back
samples/fail.json[2] lines: 1=10000 2=5000 3=40500 4=0 5=0 6=45500 7=0 8=45500 9=32000 10=13500 11=12000 12=1500 13=12000 14=6000 15=5000 16=1275 17=6275 18=8500 19=6275 taxable=6275
samples/fail.json[3] tiers error: line 19 stated 5000, recomputed 6275
samples/fail.json[3] diagnose info: line 19 stated 5000 is reproduced by cause=half-tier-only
samples/fail.json[3] lines: 1=10000 2=5000 3=40500 4=0 5=0 6=45500 7=0 8=45500 9=32000 10=13500 11=12000 12=1500 13=12000 14=6000 15=5000 16=1275 17=6275 18=8500 19=6275 taxable=6275
samples/fail.json[4] tiers error: line 19 stated 64850, recomputed 8500
samples/fail.json[4] diagnose info: line 19 stated 64850 is reproduced by cause=cap-missing
...
total: records=10 error=12 warning=0 info=11
not tax advice; not checked: lump-sum election, railroad tier 2, IRA deduction worksheets, taxes on benefits of non-residents
```

An offline checker for made-up Social Security benefit worksheets. It reads the numbers that go into IRS Publication 915 "Worksheet 1. Figuring Your Taxable Benefits", recomputes every line with exact fractions, and names the line that differs when a spreadsheet, a tax program or a chat answer states a different number. When a stated amount is wrong, it tries a short list of common wrong steps and names the first one that gives the stated amount.

**Engineering demo on made-up numbers. Not tax advice.** The tool computes no tax and gives no advice. It checks only the worksheet's own arithmetic. Use made-up numbers only. Never enter real return data, Form SSA-1099 data, names or identification numbers.

## Run

```
python3 -B -m ss_taxable_check FILE.json...
bash check
```

Python 3.9 or later, standard library only, no network, no files written.

## Input

Each file is a JSON array of one or more records. Amounts are integers or strings such as `"1234"` or `"1234.56"` (dollars, at most two decimal places). A JSON float such as `1234.5` is refused. Negative amounts are allowed only for `box5_net`, Form 1040 lines `7a` and `8`, and `stated` values.

| Key | Required | Meaning |
|---|---|---|
| `tax_year` | yes | 2025 or 2026 (the worksheet amounts are the same in both years) |
| `filing_status` | yes | `single`, `hoh`, `qss`, `mfj` or `mfs` |
| `mfs_lived_with_spouse` | only for `mfs` | true if the person lived with the spouse at any time in the year |
| `box3_gross`, `box4_repaid` | no, but both or neither | Form SSA-1099 boxes 3 and 4 |
| `box5_net` | yes | Form SSA-1099 box 5 (worksheet line 1) |
| `form_1040` | yes | object with lines `1z`, `2b`, `3b`, `4b`, `5b`, `7a`, `8` and `2a`, all required |
| `form_8815_filed` | yes | true when Form 8815 (savings bond interest exclusion) is filed |
| `schedule_b_line2` | only when `form_8815_filed` is true | used on line 3 in place of Form 1040 line 2b |
| `line5_exclusions` | no (default 0) | worksheet line 5 |
| `schedule_1_adjustments` | yes | worksheet line 7 |
| `stated` | no | amounts to compare: `line3`, `line6`, `line8`, `line10`, `line12` to `line19`, `form_1040_line_6b` |

Unknown keys, missing keys, duplicate keys, floats and bad amounts stop the run with exit 2 and one `error:` line on standard error.

The `stated` line numbers are those of Publication 915 (2026) Worksheet 1 (19 lines). The worksheet in the Form 1040 instructions is numbered differently; only `form_1040_line_6b` is the same in both.

## Checks

- `inputs`: box 5 against box 3 minus box 4; Schedule B line 2 against Form 1040 line 2b; line 3 (with Schedule B line 2 in place of line 2b when Form 8815 is filed). When box 4 is more than box 3, or line 1 is zero or less, none of the benefits are taxable.
- `tiers`: lines 2 to 19. The base amount is $32,000 for joint filers and $25,000 otherwise; the second-tier amount is $12,000 or $9,000. The worksheet stops at line 8 when line 7 is not less than line 6, and at line 10 when line 9 is not less than line 8.
- `mfs-with-spouse`: married filing separately and living with the spouse at any time skips lines 9 to 16, and line 17 is 85% of line 8. Married filing separately and living apart all year uses the single amounts and gets a reminder to check the box on Form 1040 line 6d.
- `diagnose`: for each wrong stated amount, the first of these wrong steps that gives it: `half-tier-only`, `cap-missing`, `wrong-base-amount`, `mfs-together-base-used`, `adjustments-not-subtracted`, `half-benefits-not-added`, `savings-bond-interest-not-added-back`.

Cents are carried exactly. The worksheet gives no rounding rule, so a stated whole-dollar amount that equals the exact value rounded half up is reported as `info` ("rounded to whole dollars"), not as an error. The tool does not say which rounding the IRS requires.

## Output

One line per finding, `<file>[<record>] <check> <severity>: <message>`, then the recomputed lines of each record, then a total line and this footer:

```
not tax advice; not checked: lump-sum election, railroad tier 2, IRA deduction worksheets, taxes on benefits of non-residents
```

Exit 0 when there is no `error`, 1 when there is, 2 for bad arguments or a file that cannot be read or checked.

## Not covered

The lump-sum election (Worksheets 2 to 4), railroad retirement tier 2, the IRA deduction worksheets, Worksheet A, tax on non-residents' benefits, the tax itself, state tax and the senior deduction.

## Source

IRS Publication 915 (2026), Worksheet 1 and Examples 1 to 4. IRS publications are public domain; the worksheet logic is restated here in our own words, and the samples use the publication's example numbers, which are made up.


## Contributing

Bug reports, new made-up samples and rule fixes are welcome. Open an issue at https://github.com/bde-labs/ss-taxable-check/issues or start a thread at https://github.com/bde-labs/ss-taxable-check/discussions. Run `bash check` before you send a pull request.
