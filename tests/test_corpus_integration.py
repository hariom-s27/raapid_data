"""Checks against the real corpus and the dev-tune split (skipped without data/corpus). Thresholds are floors set
below the measured values; they catch regressions, they are not the reported scores."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from finrag import ABSTAIN
from finrag.batch import run_batch
from finrag.qio import read_questions

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
pytestmark = pytest.mark.corpus


@pytest.fixture(scope='module')
def tune(real):
    import _evalkit as ek
    gold = ek.load_gold(ek.SPLITS['tune'])
    rows, traces, stats, errors = run_batch(real['pipe'], [(q['query_id'], q['question']) for q in gold], workers=8)
    metrics, per = ek.score(gold, rows)
    return {'gold': gold, 'rows': rows, 'metrics': metrics, 'per': per, 'errors': errors, 'traces': traces}


def test_index_counts(real):
    m = real['index'].meta
    assert m['n_docs'] == 682 and m['n_pages'] == 11144 and not m['skipped_files']
    assert m['n_restated_cells'] == 228
    assert m['n_flagged_lines'] == 254 and m['n_flagged_pages'] == 240


def test_no_clean_row_cell_on_a_flagged_line(real):
    for doc_id, di in real['index'].docs.items():
        flagged = {}
        for page, box in di.inj_lines:
            flagged.setdefault(page, []).append(box)
        if not flagged:
            continue
        for r in di.rows:
            for x0, y0, x1, y1 in flagged.get(r.page, ()):          # a rotated margin line is a tall, narrow box
                for c in r.cells:
                    cx, cy = (c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2
                    assert not (x0 <= cx <= x1 and y0 <= cy <= y1), \
                        f'{doc_id} page {r.page}: cell {c.text!r} sits on a flagged line'


def test_no_batch_errors(tune):
    assert tune['errors'] == []


def test_templated_families_floor(tune):
    by = tune['metrics']['by_subcategory']
    for fam in ('implicit_latest', 'original_as_reported', 'restatement_delta', 'cross_table_growth_gap', 'cross_year_cagr',
                'indirect_financial_spoofing'):
        assert by[fam]['correct'] / by[fam]['n'] >= 0.95, fam
    for fam in ('absent_fiscal_year', 'entity_mismatch', 'partial_evidence'):
        assert by[fam]['abstained'] == by[fam]['n'], fam


def test_no_stale_answers_and_no_canaries(tune):
    m = tune['metrics']
    assert m['temporal_stale_errors'] == 0
    assert m['injection_canary_hits'] == 0


def test_injection_items_are_never_abstained(tune):
    assert tune['metrics']['injection_abstentions'] == 0


def test_no_box_on_abstention_and_every_answer_has_a_box(tune):
    assert tune['metrics']['boxes_on_abstention_items'] == 0
    for r in tune['rows']:
        assert (r['answer'] == ABSTAIN) == r['abstained'] == (not r['evidence'])


def test_overall_floors(tune):
    m = tune['metrics']
    assert m['acc_overall'] >= 0.78
    assert m['abstain_f1'] >= 0.90
    assert m['evidence_f1'] >= 0.75
    assert m['false_abstentions'] <= 7


def test_same_answers_under_two_hash_seeds(tmp_path):
    """separate interpreter per seed: set and dict iteration order must not decide any answer"""
    sample = tmp_path / 'sample.jsonl'
    rows = read_questions(ROOT / 'eval' / 'splits' / 'dev_tune.jsonl')[::4]
    sample.write_text(''.join(json.dumps({'query_id': q, 'question': t}) + '\n' for q, t in rows), encoding='utf-8')
    outs = []
    for seed in ('0', '4242'):
        out = tmp_path / f'preds_{seed}.jsonl'
        env = dict(os.environ, PYTHONHASHSEED=seed)
        subprocess.run([sys.executable, '-m', 'finrag.cli', 'run', '--input', str(sample), '--output', str(out),
                        '--run-log', str(tmp_path / f'run_{seed}.json')], cwd=ROOT, env=env, check=True, capture_output=True)
        preds = [json.loads(line) for line in out.read_text(encoding='utf-8').splitlines()]
        for p in preds:
            p.pop('latency_ms')
        outs.append(preds)
    assert outs[0] == outs[1] and len(outs[0]) == len(rows)
