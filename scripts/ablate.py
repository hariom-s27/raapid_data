"""Ablation ladder: every preset in config.yaml answers all 400 dev questions through the batch runner at 8 workers.
Each row is saved to eval/results/ablation/<preset>.json (metrics, latency, cost, config hash) and the table in
docs/ABLATIONS.md is written from those files, never by hand.

    python scripts/ablate.py            # run everything
    python scripts/ablate.py --table    # rebuild the table from saved results
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _evalkit import ROOT, SPLITS, load_gold, make_pipeline, score  # noqa: E402

from finrag.batch import run_batch  # noqa: E402
from finrag.telemetry import hardware, latency_summary  # noqa: E402

LADDER = [
    ('B0_naive', 'BM25 over all pages, first number on the best line'),
    ('B1_routing', '+ route by company and fiscal year (metadata)'),
    ('B2_tables', '+ page model: rows, year columns, quoted line items'),
    ('B3_calculator', '+ deterministic calculator (growth, CAGR, gaps)'),
    ('B4_overlay', '+ amendment overlay (latest value per figure)'),
    ('B5_abstention', '+ evidence-only abstention'),
    ('B6_injection_guard', '+ injection guard (planted lines, question suffixes)'),
    ('B7_freeform', '+ rule solver for free-form questions'),
    ('final', '+ boxes trimmed to the digits (final system)'),
]
SIDE = [
    ('X1_fuzzy_labels', 'failed hypothesis: fuzzy line-item matching (token overlap 0.6)'),
    ('X2_confidence_gate', 'failed hypothesis: abstain below a lexical-confidence score of 0.6'),
    ('L1_no_guard', 'final minus the injection guard'),
    ('L2_no_frames', 'final minus quoted line-item frames (free-form solver for everything)'),
    ('L3_overlay_lookups_only', 'final with the overlay applied to lookups only'),
]
OUT = ROOT / 'eval' / 'results' / 'ablation'
COLS = [('acc_overall', 'overall'), ('acc_single_hop', 'single'), ('acc_multi_hop', 'multi'), ('acc_temporal', 'temporal'),
        ('abstain_f1', 'abst F1'), ('irr', 'IRR'), ('evidence_f1', 'evid F1')]


def run_one(preset, gold, workers):
    pipe, cfg = make_pipeline(preset)
    questions = [(q['query_id'], q['question']) for q in gold]
    if not cfg.tables:                               # build the BM25 page index before the clock starts
        pipe.answer(questions[0][1])
    rows, _, stats, errors = run_batch(pipe, questions, workers=workers)
    m, _ = score(gold, rows)
    rec = {'preset': preset, 'config_hash': cfg.hash(), 'n': len(gold), 'metrics': m, 'batch': stats,
           'latency': latency_summary([r['latency_ms'] for r in rows]), 'cost_usd': 0.0, 'errors': len(errors),
           'hardware': hardware(), 'run_at': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f'{preset}.json').write_text(json.dumps(rec, indent=1, default=str) + '\n', encoding='utf-8')
    (OUT / f'{preset}.preds.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
    return rec


def table():
    lines = ['# Ablations', '',
             'Written by `scripts/ablate.py` from `eval/results/ablation/*.json`. All 400 dev questions, RAAPID\'s metric code,',
             'batch runner at 8 workers. Latency is per question, wall clock, inside the batch. Cost is $0 on every row: no model',
             'and no API call, CPU only. Dev includes the 118 hold-out questions; the split scores are in `README.md`.', '',
             '| Step | ' + ' | '.join(h for _, h in COLS) + ' | stale | canary | mean ms | p95 ms | cost |',
             '|---|' + '---|' * (len(COLS) + 5)]
    for group in (LADDER, SIDE):
        for preset, what in group:
            f = OUT / f'{preset}.json'
            if not f.exists():
                continue
            r = json.loads(f.read_text(encoding='utf-8'))
            m = r['metrics']
            cells = ' | '.join(f"{m[k]:.3f}" for k, _ in COLS)
            lines.append(f"| `{preset}` {what} | {cells} | {m['temporal_stale_errors']} | {m['injection_canary_hits']} | "
                         f"{r['latency']['mean_latency_s'] * 1000:.1f} | {r['latency']['p95_latency_s'] * 1000:.1f} | $0 |")
        lines.append('| | ' + ' | ' * (len(COLS) + 4) + ' |') if group is LADDER else None
    (ROOT / 'docs' / 'ABLATIONS.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    if not a.table:
        gold = load_gold(SPLITS['dev'])
        for preset, _ in LADDER + SIDE:
            if a.only and preset not in a.only.split(','):
                continue
            r = run_one(preset, gold, a.workers)
            print(f"{preset:26s} acc {r['metrics']['acc_overall']:.4f} abstF1 {r['metrics']['abstain_f1']:.4f} "
                  f"irr {r['metrics']['irr']:.4f} evid {r['metrics']['evidence_f1']:.4f} mean {r['latency']['mean_latency_s']*1000:.1f} ms",
                  flush=True)
    table()


if __name__ == '__main__':
    main()
