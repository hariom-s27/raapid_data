"""Error analysis on dev-tune: every miss with its trace, bucketed by what the trace says went wrong, and the
evidence-box errors on questions that were answered correctly. Writes docs/ERROR_ANALYSIS.md.

    python scripts/error_analysis.py
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _evalkit as ek  # noqa: E402

LONG = set(ek.FREE_LONG)


def bucket(q, pred, tr):
    if q['should_abstain']:
        return 'answered a question that has no answer'
    if pred['abstained']:
        return 'abstained although the answer exists'
    if q['subcategory'] in LONG:
        return 'long multi-step question (needs reading, not row matching)'
    note = (tr.get('notes') or [''])[0]
    if 'fallback' in note:
        return 'operation not recognised (fell back to a lookup)'
    gold_pages = {(e['doc_id'], e['page']) for e in q['evidence']}
    pred_pages = {(e['doc_id'], e['page']) for e in pred['evidence']}
    if not (gold_pages & pred_pages):
        return 'wrong page (row matched elsewhere in the filing)'
    return 'right page, wrong row, column or operation'


def main():
    gold = ek.load_gold(ek.SPLITS['tune'])
    pipe, cfg = ek.make_pipeline('final')
    preds, traces = ek.run(pipe, gold)
    m, per = ek.score(gold, preds)
    pv = {p['query_id']: p for p in preds}
    gv = {q['query_id']: q for q in gold}
    ev = ek.em.evidence_scores(gv, pv)
    buckets = defaultdict(list)
    for q, r in zip(gold, per):
        if not r['correct']:
            buckets[bucket(q, pv[q['query_id']], traces[q['query_id']])].append(q['query_id'])
    lines = ['# Error analysis (dev-tune, 282 questions)', '',
             f"Written by `scripts/error_analysis.py`. Config `{cfg.hash()}`. {sum(len(v) for v in buckets.values())} misses out of "
             f"{len(gold)}; accuracy {m['acc_overall']:.4f}. Buckets come from the trace of each miss, not from reading the answers.", '',
             '| Failure mode | Misses | Share of misses | Example ids |', '|---|---|---|---|']
    total = sum(len(v) for v in buckets.values())
    for name, ids in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"| {name} | {len(ids)} | {len(ids) / total:.0%} | {', '.join(ids[:5])} |")
    by_cat = Counter(gv[i]['subcategory'] for ids in buckets.values() for i in ids)
    lines += ['', '## Misses by question family', '', '| Family | Misses |', '|---|---|']
    lines += [f'| {k} | {v} |' for k, v in by_cat.most_common()]
    # boxes: answered correctly but the boxes do not all match
    per_q = ev.get('per_query') or {}
    lines += ['', '## Box errors', '']
    wrong_box = []
    for q, r in zip(gold, per):
        p = pv[q['query_id']]
        if q['should_abstain'] or p['abstained']:
            continue
        g = {(e['doc_id'], e['page']) for e in q['evidence']}
        pp = {(e['doc_id'], e['page']) for e in p['evidence']}
        one = ek.em.evidence_scores({q['query_id']: q}, {q['query_id']: p})
        if one['evidence_f1'] < 0.999:
            wrong_box.append((q['query_id'], r['correct'], round(one['evidence_f1'], 3), sorted(g), sorted(pp)))
    right = [w for w in wrong_box if w[1]]
    lines.append(f"{len(wrong_box)} answered questions have box F1 below 1; {len(right)} of them have the correct answer.")
    lines += ['', '| Question | Answer correct | Box F1 | Gold pages | Predicted pages |', '|---|---|---|---|---|']
    for qid, ok, f1, g, pp in right + [w for w in wrong_box if not w[1]][:8]:
        lines.append(f"| {qid} | {'yes' if ok else 'no'} | {f1} | {g} | {pp} |")
    out = ek.ROOT / 'docs' / 'ERROR_ANALYSIS.md'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
