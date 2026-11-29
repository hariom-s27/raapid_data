"""Format and completeness check for a predictions file. Reads only `query_id` from the questions file.

    python scripts/check_preds.py --preds preds.jsonl --questions data/test.jsonl
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from finrag.schema import Prediction  # noqa: E402

KEYS = {'query_id', 'answer', 'abstained', 'citations', 'evidence', 'latency_ms', 'prompt_tokens', 'completion_tokens',
        'estimated_cost_usd'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--preds', required=True)
    ap.add_argument('--questions', required=True)
    ap.add_argument('--corpus-index', default=str(Path(__file__).resolve().parent.parent / 'data' / 'corpus_index.jsonl'))
    a = ap.parse_args()
    ids = [json.loads(line)['query_id'] for line in open(a.questions, encoding='utf-8') if line.strip()]
    rows = [json.loads(line) for line in open(a.preds, encoding='utf-8') if line.strip()]
    pages = {}
    if Path(a.corpus_index).exists():
        pages = {d['doc_id']: d['num_pages'] for d in map(json.loads, open(a.corpus_index, encoding='utf-8'))}
    problems = []
    if [r.get('query_id') for r in rows] != ids:
        problems.append(f'ids differ from the questions file ({len(rows)} rows, {len(ids)} questions)')
    for r in rows:
        try:
            Prediction(**r)
        except Exception as exc:                                      # noqa: BLE001
            problems.append(f"{r.get('query_id')}: {str(exc).splitlines()[-1]}")
            continue
        if set(r) != KEYS:
            problems.append(f"{r['query_id']}: keys {sorted(set(r) ^ KEYS)}")
        if r['latency_ms'] <= 0:
            problems.append(f"{r['query_id']}: latency not measured")
        for e in r['evidence']:
            if pages and (e['doc_id'] not in pages or e['page'] > pages[e['doc_id']]):
                problems.append(f"{r['query_id']}: box on a page that does not exist ({e['doc_id']} p{e['page']})")
    n = len(rows)
    absn = sum(1 for r in rows if r.get('abstained'))
    lat = sorted(r.get('latency_ms', 0) for r in rows)
    print(f'{a.preds}: {n} rows, {absn} abstentions ({absn / max(1, n):.1%}), {sum(len(r.get("evidence", [])) for r in rows)} boxes, '
          f'mean latency {sum(lat) / max(1, n):.2f} ms, max {lat[-1] if lat else 0:.2f} ms')
    if problems:
        print(f'{len(problems)} PROBLEMS')
        for p in problems[:20]:
            print('  ', p)
        return 1
    print('OK: every row satisfies the output contract and the ids match the questions file in order')
    return 0


if __name__ == '__main__':
    sys.exit(main())
