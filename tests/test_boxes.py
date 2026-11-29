"""Evidence boxes: the right cell, in PDF word coordinates, one box per operand."""
from finrag.boxes import trim_box
from finrag.pipeline import Pipeline

A = "Acme Robotics"


def ask(tiny, q, **over):
    pipe = tiny['pipe'] if not over else Pipeline(tiny['index'], tiny['cfg'].with_overrides(**over))
    return pipe.answer(q)[0]


def test_trim_box_keeps_digits_only():
    full = (100.0, 10.0, 160.0, 20.0)
    assert list(trim_box('1,234', full)) == list(full)
    x0, _, x1, _ = trim_box('$1,234', full)
    assert x0 > 100.0 and x1 == 160.0                             # the dollar sign is cut off
    x0, _, x1, _ = trim_box('(1,234)', full)
    assert x0 > 100.0 and x1 < 160.0                              # so are the brackets
    assert list(trim_box('$1,234', full, trim=False)) == list(full)


def test_lookup_boxes_the_cell(tiny):
    out = ask(tiny, f'What was {A}\'s "Total revenue" for fiscal year 2021?')
    assert out['answer'] == '1500' and out['citations'] == ['FIN_9001_FY2021_10K']
    (e,) = out['evidence']
    assert e['page'] == 2 and 375 < e['bbox'][0] < 385 and e['bbox'][2] < 420


def test_box_count_equals_operand_count(tiny):
    lookup = ask(tiny, f'What was {A}\'s "Total revenue" for fiscal year 2021?')
    cagr = ask(tiny, f'Taking "Total revenue" for 2019 from {A}\'s annual report (Form 10-K) for fiscal year 2020 and for '
                     '2021 from its annual report for fiscal year 2021, what was the compound annual growth rate (CAGR) of '
                     '"Total revenue" between 2019 and 2021? Express it as a percentage rounded to two decimal places.')
    gap = ask(tiny, f'According to {A}\'s annual report (Form 10-K) for fiscal year 2021, what is the difference, in '
                    'percentage points, between the year-over-year growth rate of "Total revenue" and that of "Cost of sales" '
                    'from 2020 to 2021?')
    assert (len(lookup['evidence']), len(cagr['evidence']), len(gap['evidence'])) == (1, 2, 4)


def test_duplicated_number_boxes_the_asked_year_column(tiny):
    """1,200 is printed twice (fiscal 2020 column of two filings) and (700) twice; the box must follow row and year"""
    out = ask(tiny, f'In its original annual report (Form 10-K) for fiscal year 2021, before any subsequent amendment, '
                    f'what amount did {A} report for "Cost of sales" for fiscal 2020?')
    assert out['answer'] == '-700' and out['citations'] == ['FIN_9001_FY2021_10K']
    (e,) = out['evidence']
    assert e['bbox'][0] > 460                                # the 2020 column of the 2021 report, not its 2021 column


def test_box_is_the_pdf_word_box(tiny):
    import fitz
    out = ask(tiny, f'What was {A}\'s "Total revenue" for fiscal year 2021?', box_trim=False)
    (e,) = out['evidence']
    page = fitz.open(str(tiny['data'] / 'corpus' / 'FIN_9001_FY2021_10K.pdf'))[e['page'] - 1]
    words = [w for w in page.get_text('words') if w[4] == '1,500']
    assert len(words) == 1
    assert [round(v, 2) for v in words[0][:4]] == [round(v, 2) for v in e['bbox']]
    trimmed = ask(tiny, f'What was {A}\'s "Total revenue" for fiscal year 2021?')['evidence'][0]['bbox']
    assert trimmed[0] >= e['bbox'][0] - 0.01 and trimmed[2] <= e['bbox'][2] + 0.01
