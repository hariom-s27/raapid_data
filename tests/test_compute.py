"""Numbers and arithmetic: parsing printed values, the calculator conventions, answer formatting."""
import math

import pytest

from finrag.compute import Undefined, cagr, delta, format_lookup, format_number, growth, growth_gap, parse_rounding, ratio
from finrag.pdf_parse import parse_number
from finrag.textnorm import squash, years_in


@pytest.mark.parametrize('tok,value,pct', [
    ('1,234', 1234.0, False), ('(1,234)', -1234.0, False), ('$30', 30.0, False), ('30', 30.0, False),
    ('12.5%', 12.5, True), ('-7.25', -7.25, False), ('−412', -412.0, False), ('– 5', None, None),
    ('$(0.04)', -0.04, False), ('.95', 0.95, False),
])
def test_parse_number(tok, value, pct):
    got = parse_number(tok)
    if value is None:
        assert got is None or got[0] == -5.0          # a dash followed by a space is not one token in real pages
    else:
        assert got is not None and got[0] == pytest.approx(value) and got[1] == pct


def test_parse_number_rejects_words():
    assert parse_number('revenue') is None and parse_number('N/A') is None and parse_number('—') is None


def test_thirty_is_thirty():
    """regression: a character-class range once swallowed digits and "30" parsed as 0"""
    assert parse_number('30')[0] == 30.0 and parse_number('3,000')[0] == 3000.0


def test_arithmetic_conventions():
    assert growth(150, 120) == pytest.approx(25.0)
    assert growth(-50, -100) == pytest.approx(50.0)               # divided by |old|
    assert growth_gap(150, 120, 110, 100) == pytest.approx(15.0)
    assert cagr(100, 121, 2) == pytest.approx(10.0)
    assert delta(140, 150) == -10
    assert ratio(1, 4) == 0.25
    with pytest.raises(Undefined):
        growth(5, 0)
    with pytest.raises(Undefined):
        cagr(-1, 5, 3)
    with pytest.raises(Undefined):
        ratio(1, 0)


def test_number_formatting():
    assert format_number(25.0, 2) == '25'
    assert format_number(-21.0656, 2) == '-21.07'
    assert format_number(0.1 + 0.2) == '0.3'
    assert format_number(-0.00001, 2) == '0'                      # no "-0"
    assert format_lookup(1234.0) == '1234' and format_lookup(-0.04) == '-0.04'
    assert not math.isnan(float(format_number(1e-12)))
    assert parse_rounding('rounded to two decimal places') == 2
    assert parse_rounding('Round to one decimal place.') == 1
    assert parse_rounding('What was revenue?') is None


def test_text_helpers():
    assert squash('Total  Revenue (1)') == squash('total revenue(1)')
    assert years_in('from 2016 to 2018, not 12,2019 or 2,020 but FY 2021.') == [2016, 2018, 2021]
