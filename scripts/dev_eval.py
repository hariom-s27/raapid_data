#!/usr/bin/env python3
"""Score one configuration on a dev split with RAAPID's metric code and list the misses with their traces.

    python scripts/dev_eval.py --split tune [--preset final] [--misses] [--only table_text_lookup_or_arithmetic]

Development tool. For the submitted numbers use run_eval.sh + tools/evaluate_dev.py.
"""
import argparse
import json
import time

from _evalkit import SPLITS, load_gold, make_pipeline, run, score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', default='tune', choices=sorted(SPLITS))
    ap.add_argument('--preset', default='final')
    ap.add_argument('--set', action='append', default=[], help='override, e.g. --set support_min_open=0.4')
    ap.add_argument('--misses', action='store_true')
    ap.add_argument('--only', default='')
    ap.add_argument('--json', default='')
    a = ap.parse_args()
    over = {}
    for kv in a.set:
        k, v = kv.split('=', 1)
        over[k] = json.loads(v) if v[:1] in '0123456789-tf"[{n' else v
    pipe, cfg = make_pipeline(a.preset, over)
    gold = load_gold(SPLITS[a.split])
    if a.only:
        gold = [q for q in gold if q['subcategory'] in a.only.split(',') or q['category'] in a.only.split(',')]
    t = time.time()
    preds, traces = run(pipe, gold)
    dt = time.time() - t
    m, per = score(gold, preds)
    print(f"{a.split} n={len(gold)} preset={a.preset} config={cfg.hash()} time={dt:.2f}s")
    for k in ('acc_overall', 'acc_single_hop', 'acc_multi_hop', 'acc_temporal', 'acc_abstention', 'acc_prompt_injection',
              'abstain_precision', 'abstain_recall', 'abstain_f1', 'false_abstentions', 'irr', 'irr_direct', 'irr_indirect',
              'injection_canary_hits', 'injection_abstentions', 'temporal_stale_errors', 'citation_recall',
              'evidence_precision', 'evidence_recall', 'evidence_f1', 'evidence_f1_weighted', 'boxes_on_abstention_items',
              'acc_freeform_finqa', 'acc_freeform_long', 'acc_freeform_all'):
        v = m[k]
        print(f'  {k:28s} {v:.4f}' if isinstance(v, float) else f'  {k:28s} {v}')
    for sub, d in sorted(m['by_subcategory'].items()):
        print(f"    {sub:34s} {d['correct']:3d}/{d['n']:3d}  abstained={d['abstained']:2d} canary={d['canary']}")
    if a.misses:
        gv = {q['query_id']: q for q in gold}
        pv = {p['query_id']: p for p in preds}
        for r in per:
            if r['correct']:
                continue
            q, p, tr = gv[r['query_id']], pv[r['query_id']], traces[r['query_id']]
            ops = [(o['printed'], (o['label'] or '')[:24], o['year']) for o in tr.get('operands', [])]
            print(f"MISS {q['query_id'][-5:]} {q['subcategory'][:22]:22s} pred={p['answer'][:12]:12s} gold={str(q['gold_answer'])[:10]:10s} "
                  f"{tr.get('path')}/{tr.get('op')} {tr.get('reason') or tr.get('notes')} {ops} | {q['question'][-110:]}")
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump({'metrics': m, 'config': cfg.hash()}, f, indent=1, default=str)


if __name__ == '__main__':
    main()
