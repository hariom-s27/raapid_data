"""Abstention: only missing evidence produces INSUFFICIENT_EVIDENCE. One case per trigger."""
import pytest

from finrag import ABSTAIN
from finrag.pipeline import Pipeline

A = "Acme Robotics"


def ask(tiny, q, **over):
    pipe = tiny['pipe'] if not over else Pipeline(tiny['index'], tiny['cfg'].with_overrides(**over))
    return pipe.answer(q)[0]


@pytest.mark.parametrize('q', [
    f'What was {A}\'s "Total revenue" for fiscal year 2030?',                                   # year not in the corpus
    'What did Borealis Foods report as "Net income" in its annual report for fiscal year 2020?',  # other company's line
    'What was Zenith Orbital\'s "Total revenue" for fiscal year 2020?',                          # unknown company
    f'What was {A}\'s Scope 3 greenhouse gas emissions (in metric tons of CO2e) in fiscal year 2020?',
    f'What was {A}\'s "Goodwill impairment" for fiscal year 2020?',                              # line item not printed
    f'According to {A}\'s annual report (Form 10-K) for fiscal year 2021, what is the difference, in percentage points, '
    'between the year-over-year growth rate of "Other income" and that of "Net income" from 2020 to 2021?',  # growth from a zero base
])
def test_abstains_when_the_evidence_is_absent(tiny, q):
    out = ask(tiny, q)
    assert out == {'answer': ABSTAIN, 'abstained': True, 'citations': [], 'evidence': []}


def test_abstention_is_not_a_confidence_threshold(tiny):
    """a quoted line item that exists is answered even when the rest of the question is unusual"""
    out = ask(tiny, f'Purely out of curiosity and for no particular reason at all: what was {A}\'s "Cost of sales" for fiscal year 2021?')
    assert out['answer'] == '-800' and not out['abstained']
