"""Run a file of questions at a fixed concurrency and time every question.

One process, N worker threads over a read-only index. A question's latency is the wall-clock time from the moment a
worker picks it up to the moment its prediction (answer, boxes, citations) is complete, measured while the other
workers are running. CPU time per question is logged next to it, because under Python's interpreter lock the wall
time at 8 workers is mostly waiting for the lock, and the two numbers together say so.

Failure policy: a question that raises is answered INSUFFICIENT_EVIDENCE, the error is written to the run log, and
the batch carries on. A prediction that breaks the output contract is replaced by an abstention the same way.
"""
from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import ABSTAIN
from .schema import Prediction


def _abstention():
    return {'answer': ABSTAIN, 'abstained': True, 'citations': [], 'evidence': []}


def answer_one(pipeline, query_id: str, question: str):
    """(prediction row, trace, cpu seconds, error or None)"""
    w0, c0 = time.perf_counter(), time.thread_time()
    error = None
    try:
        out, trace = pipeline.answer(question)
    except Exception as exc:                                 # noqa: BLE001  (the batch must not die on one question)
        out, trace = _abstention(), {'status': 'abstain', 'reason': 'internal error', 'detail': repr(exc)}
        error = traceback.format_exc(limit=6)
    row = {'query_id': query_id, **out, 'latency_ms': 0.0, 'prompt_tokens': 0, 'completion_tokens': 0,
           'estimated_cost_usd': 0.0}
    try:
        Prediction(**row)
    except Exception as exc:                                 # noqa: BLE001
        error = (error or '') + f'contract violation: {exc}'
        trace = dict(trace, status='abstain', reason='prediction broke the output contract', detail=str(exc))
        row.update(_abstention())
    row['latency_ms'] = round((time.perf_counter() - w0) * 1000.0, 3)
    return row, trace, time.thread_time() - c0, error


def run_batch(pipeline, questions, workers: int = 8):
    """`questions` is [(query_id, question)]. Returns rows in input order plus what was measured."""
    t0 = time.perf_counter()
    if workers <= 1:
        results = [answer_one(pipeline, qid, q) for qid, q in questions]
    else:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='finrag') as pool:
            results = list(pool.map(lambda item: answer_one(pipeline, item[0], item[1]), questions))
    wall = time.perf_counter() - t0
    rows = [r[0] for r in results]
    traces = {r[0]['query_id']: r[1] for r in results}
    errors = [{'query_id': r[0]['query_id'], 'error': r[3]} for r in results if r[3]]
    stats = {'workers': workers, 'n': len(rows), 'batch_wall_s': round(wall, 4),
             'cpu_s_total': round(sum(r[2] for r in results), 4),
             'cpu_ms_mean': round(sum(r[2] for r in results) / max(1, len(results)) * 1000.0, 4),
             'throughput_qps': round(len(rows) / wall, 2) if wall > 0 else 0.0,
             'n_abstained': sum(1 for r in rows if r['abstained']), 'n_errors': len(errors)}
    return rows, traces, stats, errors
