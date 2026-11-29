"""Restatements: the latest authoritative value wins unless the question asks for the original."""
from finrag.pipeline import Pipeline

A = "Acme Robotics"


def ask(tiny, q, **over):
    pipe = tiny['pipe'] if not over else Pipeline(tiny['index'], tiny['cfg'].with_overrides(**over))
    return pipe.answer(q)[0]


def test_latest_value_comes_from_the_amendment(tiny):
    out = ask(tiny, f'What was {A}\'s "Net income" for fiscal year 2020?')
    assert out['answer'] == '140' and out['citations'] == ['FIN_9001_FY2020_10KA']


def test_overlay_off_returns_the_stale_value(tiny):
    out = ask(tiny, f'What was {A}\'s "Net income" for fiscal year 2020?', overlay=False)
    assert out['answer'] == '150'


def test_original_as_reported_ignores_the_amendment(tiny):
    out = ask(tiny, 'In its original annual report (Form 10-K) for fiscal year 2020, before any subsequent amendment, '
                    f'what amount did {A} report for "Net income" for fiscal 2020?')
    assert out['answer'] == '150' and out['citations'] == ['FIN_9001_FY2020_10K']


def test_restatement_delta_cites_both_filings(tiny):
    out = ask(tiny, f'By how much did {A}\'s later amendment/restatement change "Net income" for fiscal year 2020 compared '
                    'with the amount originally reported in its fiscal 2020 annual report? Report the restated amount '
                    'minus the original amount.')
    assert out['answer'] == '-10' and sorted(out['citations']) == ['FIN_9001_FY2020_10K', 'FIN_9001_FY2020_10KA']
    assert len(out['evidence']) == 2


def test_growth_gap_uses_restated_operand(tiny):
    out = ask(tiny, f'According to {A}\'s annual report (Form 10-K) for fiscal year 2021, what is the difference, in '
                    'percentage points, between the year-over-year growth rate of "Total revenue" and that of "Net income" '
                    'from 2020 to 2021? Compute it as the growth of "Total revenue" minus the growth of "Net income", '
                    'rounded to two decimal places.')
    assert out['answer'] == '-25' and len(out['evidence']) == 4          # 25% - (210-140)/140


def test_two_amendments_on_one_cell_later_filing_date_wins():
    from types import SimpleNamespace
    from finrag.temporal import Overlay
    box = (1.0, 1.0, 2.0, 2.0)
    docs = {'FIN_7001_FY2019_10KA': SimpleNamespace(amend=[('Net income', 2019, 110.0, 1, box), ('Total revenue', 2019, 900.0, 1, box)]),
            'FIN_7001_FY2019_10KA2': SimpleNamespace(amend=[('Net income', 2019, 125.0, 1, box)]),
            'FIN_7001_FY2019_RN': SimpleNamespace(amend=[('Net income', 2018, 90.0, 1, box), ('Total revenue', 2019, 880.0, 1, box)])}
    corpus = [{'doc_id': 'FIN_7001_FY2019_10KA', 'filing_date': '2020-06-01', 'supersedes_doc_id': 'FIN_7001_FY2019_10K'},
              {'doc_id': 'FIN_7001_FY2019_10KA2', 'filing_date': '2020-09-01', 'supersedes_doc_id': 'FIN_7001_FY2019_10KA'},
              {'doc_id': 'FIN_7001_FY2019_RN', 'filing_date': '2020-03-01', 'supersedes_doc_id': 'FIN_7001_FY2019_10K'}]
    ov = Overlay(SimpleNamespace(docs=docs, corpus=corpus))
    assert ov.latest('7001', 'Net income', 2019).value == 125.0          # the second amendment restates the same figure
    # two filings restate the same figure and neither supersedes the other: the later filing date wins (June over March)
    assert ov.latest('7001', 'Total revenue', 2019).value == 900.0
    assert ov.latest('7001', 'Net income', 2018).value == 90.0           # keyed by the cell's own year, not the filing's
    assert ov.latest('7001', 'net  INCOME', 2019).value == 125.0         # label compared without case and spacing
    assert ov.latest('7001', 'Net income', 2017) is None
