"""Arithmetic and answer formatting. The only module that does maths on operands.

Formulas were recovered from the dev gold operands and reproduce the gold answers exactly:
growth gap 54/54, CAGR 36/36, restatement delta 23/23 (docs/DECISIONS.md D11).
"""
from __future__ import annotations

import re
from dataclasses import dataclass


class Undefined(ArithmeticError):
    """the operation has no defined result for these operands (division by zero, CAGR of a non-positive ratio)"""


@dataclass(slots=True)
class Operand:
    value: float
    doc_id: str
    page: int
    bbox: tuple                 # the word box of the printed number
    text: str = ''              # the printed token, e.g. "$16,351" or "(186)"
    label: str = ''
    year: int | None = None
    pct: bool = False
    scale: float | None = None  # set only for prose numbers followed by thousand / million / billion
    source: str = 'cell'        # cell | overlay | prose


def same_scale(ops):
    """values of the operands on one scale. Table cells carry no scale and are left as printed; two prose numbers
    with different explicit scales ("$1.2 billion" and "$300 million") are brought to the first one's scale."""
    scales = [o.scale for o in ops if o.scale]
    if len(set(scales)) <= 1:
        return [o.value for o in ops]
    base = ops[0].scale or scales[0]
    return [o.value * (o.scale / base) if o.scale else o.value for o in ops]


def growth(new: float, old: float) -> float:
    if old == 0:
        raise Undefined('growth from a zero base')
    return (new - old) / abs(old) * 100.0


def growth_gap(a_new, a_old, b_new, b_old) -> float:
    return growth(a_new, a_old) - growth(b_new, b_old)


def cagr(start: float, end: float, years: int) -> float:
    if years == 0 or start == 0:
        raise Undefined('CAGR needs a non-zero start value and at least one year')
    r = end / start
    if r <= 0:
        raise Undefined('CAGR of a non-positive ratio')
    return (r ** (1.0 / abs(years)) - 1.0) * 100.0


def delta(restated: float, original: float) -> float:
    return restated - original


def ratio(a: float, b: float) -> float:
    if b == 0:
        raise Undefined('division by zero')
    return a / b


def format_number(x: float, ndigits: int | None = None) -> str:
    """one number, no unit, no thousands separator, sign as computed. Rounding as asked, otherwise up to 4 decimals."""
    x = round(float(x), ndigits if ndigits is not None else 4)
    s = f'{x:.{ndigits if ndigits is not None else 4}f}'
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def format_lookup(x: float) -> str:
    """a printed value as printed: full precision, no rounding beyond float noise"""
    s = f'{float(x):.6f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


_WORD_N = {'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6}
_ROUND = re.compile(r'round(?:ed|ing)?\s+(?:it\s+|the\s+\w+\s+)?to\s+(\w+)\s+decimal', re.I)
_ROUND_DP = re.compile(r'\b(\d)\s*(?:dp|d\.p\.|decimal places?)\b', re.I)
_NEAREST = re.compile(r'to the nearest (?:whole number|integer|million|thousand|billion|dollar|whole)', re.I)


def parse_rounding(text: str):
    m = _ROUND.search(text)
    if m:
        w = m.group(1).lower()
        if w in _WORD_N:
            return _WORD_N[w]
        if w.isdigit():
            return int(w)
    m = _ROUND_DP.search(text)
    if m:
        return int(m.group(1))
    if _NEAREST.search(text):
        return 0
    return None


def apply_op(op: str, v: list) -> float:
    """arithmetic for the free-form programs: lookup, sum, avg, diff, pct_change, pct_of, ratio (values already on one scale)"""
    if op == 'lookup':
        return v[0]
    if op == 'sum':
        return sum(v)
    if op == 'avg':
        return sum(v) / len(v)
    if len(v) < 2:
        raise Undefined('two operands are needed')
    a, b = v[0], v[1]
    if op == 'diff':
        return a - b
    if op == 'pct_change':
        if b == 0:
            raise Undefined('change from a zero base')
        if a < 0 and b < 0:                  # two losses or two outflows: compare magnitudes
            a, b = abs(a), abs(b)
        return (a - b) / abs(b) * 100.0
    if b == 0:
        raise Undefined('division by zero')
    if op == 'pct_of':
        return abs(a) / abs(b) * 100.0
    if op == 'ratio':
        return abs(a) / abs(b)
    raise Undefined(f'unknown operation {op}')
