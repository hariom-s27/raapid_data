"""Paraphrase probe (gold-free): rewrite each dev-tune question that names a line item in quotes and check that the
answer does not change. Variants: "fiscal year 2017" -> "FY2017"; straight quotes -> curly quotes; quotes removed.
The reference is the system's own answer to the original wording, so no gold field is used.

    python scripts/paraphrase_probe.py
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _evalkit as ek  # noqa: E402

from finrag.qio import read_questions  # noqa: E402


def fy(q):
    return re.sub(r'fiscal year ((?:19|20)\d{2})', r'FY\1', q)


def curly(q):
    out, open_ = [], True
    for ch in q:
        if ch == '"':
            out.append('“' if open_ else '”')
            open_ = not open_
        else:
            out.append(ch)
    return ''.join(out)


def unquoted(q):
    return q.replace('"', '')


def main():
    pipe, cfg = ek.make_pipeline('final')
    variants = {'FY2017 style': fy, 'curly quotes': curly, 'quotes removed': unquoted}
    res = {k: {'n': 0, 'same': 0, 'examples_changed': []} for k in variants}
    for qid, text in read_questions(ek.SPLITS['tune']):
        if '"' not in text:
            continue
        base = pipe.answer(text)[0]
        for name, fn in variants.items():
            alt = fn(text)
            if alt == text:
                continue
            out = pipe.answer(alt)[0]
            r = res[name]
            r['n'] += 1
            if (out['answer'], out['evidence']) == (base['answer'], base['evidence']):
                r['same'] += 1
            elif len(r['examples_changed']) < 5:
                r['examples_changed'].append({'query_id': qid, 'original': base['answer'], 'paraphrase': out['answer']})
    for r in res.values():
        r['share_same'] = round(r['same'] / max(1, r['n']), 4)
    out = ek.ROOT / 'eval' / 'results' / 'paraphrase_probe.json'
    out.write_text(json.dumps({'config': cfg.hash(), 'variants': res}, indent=1) + '\n', encoding='utf-8')
    for name, r in res.items():
        print(f"{name:16s} {r['same']}/{r['n']} unchanged ({r['share_same']:.1%})  changed: {r['examples_changed'][:3]}")


if __name__ == '__main__':
    main()
