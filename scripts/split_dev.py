#!/usr/bin/env python3
"""Split data/dev.jsonl into dev_tune (~70%) and dev_holdout (~30%), stratified by subcategory.

    python scripts/split_dev.py [--seed 20261129] [--holdout 0.30]

Evaluation tooling only: it reads the gold `subcategory` field to stratify. The inference code never imports this.
The split is deterministic: questions are sorted by query_id inside each subcategory, shuffled with a seeded
random.Random, and the first round(n * holdout) go to the hold-out. Hashes are written to eval/splits/SPLIT_HASHES.txt.
"""
import argparse
import hashlib
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dev', default=os.path.join(ROOT, 'data', 'dev.jsonl'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'eval', 'splits'))
    ap.add_argument('--seed', type=int, default=20261129)
    ap.add_argument('--holdout', type=float, default=0.30)
    a = ap.parse_args()
    with open(a.dev, encoding='utf-8') as f:
        lines = [ln for ln in f.read().splitlines() if ln.strip()]
    rows = [json.loads(ln) for ln in lines]
    by_sub = {}
    for ln, r in zip(lines, rows):
        by_sub.setdefault(r['subcategory'], []).append((r['query_id'], ln))
    tune, hold = [], []
    rng = random.Random(a.seed)
    for sub in sorted(by_sub):
        items = sorted(by_sub[sub])
        rng.shuffle(items)
        k = int(round(len(items) * a.holdout))
        hold += items[:k]
        tune += items[k:]
    os.makedirs(a.out, exist_ok=True)
    report = []
    for name, items in (('dev_tune.jsonl', tune), ('dev_holdout.jsonl', hold)):
        items = sorted(items)
        path = os.path.join(a.out, name)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            for _, ln in items:
                f.write(ln + '\n')
        h = hashlib.sha256(open(path, 'rb').read()).hexdigest()
        report.append(f'{h}  {name}  n={len(items)}')
    report.append(f'seed={a.seed} holdout={a.holdout} source_sha256={hashlib.sha256(open(a.dev, "rb").read()).hexdigest()}')
    with open(os.path.join(a.out, 'SPLIT_HASHES.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(report) + '\n')
    print('\n'.join(report))


if __name__ == '__main__':
    main()
