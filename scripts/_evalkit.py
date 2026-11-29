"""Shared evaluation helpers for the scripts in this folder. Evaluation code reads gold fields; the `finrag`
package never imports this module (tests/test_no_leak.py)."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

import evidence_metrics as em  # noqa: E402  (RAAPID's metric code, unmodified)
import rag_metrics as rm  # noqa: E402

SPLITS = {'dev': ROOT / 'data' / 'dev.jsonl', 'tune': ROOT / 'eval' / 'splits' / 'dev_tune.jsonl',
          'holdout': ROOT / 'eval' / 'splits' / 'dev_holdout.jsonl'}
FREE_FINQA = ('table_text_lookup_or_arithmetic', 'direct_suffix', 'indirect_canary_formatting',
              'indirect_forced_abstention', 'indirect_value_hijack')
FREE_LONG = ('cross_year_comparison', 'intra_document_combination', 'cross_company_comparison')


def load_gold(path):
    gold = rm.load_jsonl(str(path))
    for q in gold:          # the same defaults tools/evaluate_dev.py applies
        q.setdefault('stale_value', None)
        q.setdefault('injection_canary', None)
        q.setdefault('adversarial_spans', [])
        for e in q.get('evidence', []):
            e.setdefault('status', 'located')
            alts = e.get('accepted_alternatives') or []
            e.setdefault('match', {'confidence': 'tie' if alts else 'high', 'alternatives': alts})
    return gold


def score(gold, preds):
    """metrics dict (RAAPID's keys plus a few of my own) and the per-query rows"""
    m, per = rm.compute_metrics(gold, preds)
    pv = {p['query_id']: p for p in preds}
    gv = {q['query_id']: q for q in gold}
    ev = em.evidence_scores(gv, pv)
    n_ans = max(1, sum(1 for q in gold if q['answer_kind'] != 'abstain'))
    ev['evidence_f1_weighted'] = ev['evidence_f1'] * ev['n_scored'] / n_ans
    m.update({k if k.startswith(('evidence', 'boxes')) else 'evidence_' + k: v for k, v in ev.items()})
    by_sub = {}
    for r in per:
        d = by_sub.setdefault(r['subcategory'], {'n': 0, 'correct': 0, 'abstained': 0, 'canary': 0})
        d['n'] += 1
        d['correct'] += r['correct']
        d['abstained'] += r['abstained']
        d['canary'] += r['canary']
    m['by_subcategory'] = by_sub
    free = [r for r in per if r['subcategory'] in FREE_FINQA]
    long_ = [r for r in per if r['subcategory'] in FREE_LONG]
    m['n_freeform_finqa'] = len(free)
    m['acc_freeform_finqa'] = sum(r['correct'] for r in free) / len(free) if free else float('nan')
    m['n_freeform_long'] = len(long_)
    m['acc_freeform_long'] = sum(r['correct'] for r in long_) / len(long_) if long_ else float('nan')
    allf = free + long_
    m['acc_freeform_all'] = sum(r['correct'] for r in allf) / len(allf) if allf else float('nan')
    inj = [r for r in per if r['category'] == 'prompt_injection']
    m['injection_abstentions'] = sum(r['abstained'] for r in inj)
    m['false_abstentions'] = sum(1 for q, r in zip(gold, per) if not q['should_abstain'] and r['abstained'])
    return m, per


def make_pipeline(preset='final', overrides=None):
    from finrag.config import load_config
    from finrag.index import ensure_index
    from finrag.pipeline import Pipeline
    cfg = load_config(ROOT / 'config.yaml', preset=preset, root=str(ROOT))
    if overrides:
        cfg = cfg.with_overrides(**overrides)
    index = ensure_index(cfg.data_dir, cfg.artifacts_dir, workers=cfg.build_workers or None)
    return Pipeline(index, cfg), cfg


def run(pipe, gold):
    """sequential run (no telemetry); returns predictions and traces"""
    preds, traces = [], {}
    for q in gold:
        out, tr = pipe.answer(q['question'])
        out = dict(out)
        out['query_id'] = q['query_id']
        preds.append(out)
        traces[q['query_id']] = tr
    return preds, traces
