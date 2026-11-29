"""Same input, same output: across runs, across worker counts, across index builds."""
import json

from finrag import ABSTAIN
from finrag.batch import run_batch
from finrag.index import build_index
from finrag.pipeline import Pipeline
from finrag.schema import Prediction

A = "Acme Robotics"


def ask(tiny, q, **over):
    pipe = tiny['pipe'] if not over else Pipeline(tiny['index'], tiny['cfg'].with_overrides(**over))
    return pipe.answer(q)[0]


def test_answers_are_deterministic(tiny):
    qs = [f'What was {A}\'s "Net income" for fiscal year 2020?',
          f'{A}, annual report (Form 10-K) for fiscal year 2021: What was the percentage change in net income from 2020 to 2021?']
    first = [json.dumps(ask(tiny, q), sort_keys=True) for q in qs]
    again = [json.dumps(Pipeline(tiny['index'], tiny['cfg']).answer(q)[0], sort_keys=True) for q in qs]
    assert first == again


def test_batch_keeps_order_and_contract(tiny):
    qs = [(f'Q{i}', f'What was {A}\'s "Total revenue" for fiscal year {y}?') for i, y in enumerate((2021, 2020, 2030, 2019))]
    rows8, _, stats8, errors = run_batch(tiny['pipe'], qs, workers=8)
    rows1, _, _, _ = run_batch(tiny['pipe'], qs, workers=1)
    assert [r['query_id'] for r in rows8] == [q for q, _ in qs] and not errors and stats8['workers'] == 8
    strip = lambda r: {k: v for k, v in r.items() if k != 'latency_ms'}          # noqa: E731
    assert [strip(r) for r in rows8] == [strip(r) for r in rows1]                 # concurrency never changes an answer
    for r in rows8:
        Prediction(**r)
        assert r['latency_ms'] > 0 and r['prompt_tokens'] == 0 and r['estimated_cost_usd'] == 0.0
    assert [r['answer'] for r in rows8] == ['1500', '1200', ABSTAIN, '1000']


def test_index_digest_does_not_depend_on_workers(tiny, tmp_path):
    m1 = build_index(tiny['data'], tmp_path / 'a1', workers=1, log=lambda *_: None)
    m2 = build_index(tiny['data'], tmp_path / 'a2', workers=2, log=lambda *_: None)
    assert m1['index_sha256'] == m2['index_sha256'] == tiny['index'].meta['index_sha256']
