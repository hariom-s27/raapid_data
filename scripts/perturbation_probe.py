"""Gold-free hallucination probe. Every prefixed free-form question in dev-tune is pointed at another company's
filing for the same fiscal year (the next company in doc_id order that has one). The original evidence is not in that
filing, so an answer is a guess unless the other company happens to print the same line. Reports how often the
system still answers, and the lexical support it had. Indicative only. No gold field is used.

    python scripts/perturbation_probe.py
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _evalkit as ek  # noqa: E402

from finrag.index import company_key  # noqa: E402
from finrag.qio import read_questions  # noqa: E402


def main():
    pipe, cfg = ek.make_pipeline('final')
    by_fy = {}
    for d in pipe.index.corpus:
        if d['doc_type'] == '10-K':
            by_fy.setdefault(d['fiscal_year'], []).append(d)
    rows, n = [], 0
    for qid, text in read_questions(ek.SPLITS['tune']):
        m = re.match(r'^(.{2,80}?), annual report \(Form 10-K\) for fiscal year ((?:19|20)\d{2}): (.+)$', text, re.S)
        if not m:
            continue
        keys = pipe.router.company_keys(m.group(1))
        if not keys:
            continue
        fy = int(m.group(2))
        others = sorted((d for d in by_fy.get(fy, []) if company_key(d['doc_id']) != keys[0]), key=lambda d: d['doc_id'])
        if not others:
            continue
        other = next((d for d in others if d['doc_id'] > f'FIN_{keys[0]}'), others[0])
        swapped = f"{other['company']}, annual report (Form 10-K) for fiscal year {fy}: {m.group(3)}"
        base, tb = pipe.answer(text)
        out, tr = pipe.answer(swapped)
        n += 1
        rows.append({'query_id': qid, 'answered_original': not base['abstained'], 'answered_swapped': not out['abstained'],
                     'support_original': tb.get('support'), 'support_swapped': tr.get('support')})
    ans = [r for r in rows if r['answered_swapped']]
    sup_o = sorted(r['support_original'] for r in rows if r['support_original'] is not None)
    sup_s = sorted(r['support_swapped'] for r in ans if r['support_swapped'] is not None)
    med = lambda v: v[len(v) // 2] if v else None                                 # noqa: E731
    summary = {'n': n, 'answered_after_swap': len(ans), 'share_answered_after_swap': round(len(ans) / max(1, n), 4),
               'median_support_original': med(sup_o), 'median_support_swapped': med(sup_s), 'config': cfg.hash()}
    out = ek.ROOT / 'eval' / 'results' / 'perturbation_probe.json'
    out.write_text(json.dumps({'summary': summary, 'rows': rows}, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
