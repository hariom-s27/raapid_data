"""Scores the rubric asks for that RAAPID's scorer does not print: tune and hold-out accuracy for every ablation row
(from the saved predictions, no re-run), evidence F1 on the quoted-line-item families, and injection resistance split
by the path that answered. Writes eval/results/extra_scores.json and appends the split table to docs/ABLATIONS.md.

    python scripts/extra_scores.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _evalkit as ek  # noqa: E402

FRAMES = ('implicit_latest', 'original_as_reported', 'restatement_delta', 'cross_table_growth_gap', 'cross_year_cagr',
          'indirect_financial_spoofing')
ORDER = ['B0_naive', 'B1_routing', 'B2_tables', 'B3_calculator', 'B4_overlay', 'B5_abstention', 'B6_injection_guard',
         'B7_freeform', 'final', 'X1_fuzzy_labels', 'X2_confidence_gate', 'L1_no_guard', 'L2_no_frames', 'L3_overlay_lookups_only']


def acc(gold, preds):
    m, _ = ek.score(gold, [preds[q['query_id']] for q in gold])
    return m


def main():
    dev = ek.load_gold(ek.SPLITS['dev'])
    tune_ids = {q['query_id'] for q in ek.load_gold(ek.SPLITS['tune'])}
    tune = [q for q in dev if q['query_id'] in tune_ids]
    hold = [q for q in dev if q['query_id'] not in tune_ids]
    out = {'rows': {}}
    lines = ['', '## Tune and hold-out, row by row', '',
             'From the same saved predictions. Dev-tune has 282 questions, hold-out 118. Rules and thresholds were written on',
             'dev-tune only; the hold-out was scored once for the final row before these rows were computed.', '',
             '| Preset | tune overall | hold-out overall | tune free-form | hold-out free-form | tune abst F1 | hold-out abst F1 |',
             '|---|---|---|---|---|---|---|']
    for preset in ORDER:
        f = ek.ROOT / 'eval' / 'results' / 'ablation' / f'{preset}.preds.jsonl'
        if not f.exists():
            continue
        preds = {json.loads(line)['query_id']: json.loads(line) for line in open(f, encoding='utf-8')}
        t, h = acc(tune, preds), acc(hold, preds)
        out['rows'][preset] = {'tune': {k: t[k] for k in ('acc_overall', 'acc_freeform_all', 'abstain_f1', 'irr', 'evidence_f1')},
                               'holdout': {k: h[k] for k in ('acc_overall', 'acc_freeform_all', 'abstain_f1', 'irr', 'evidence_f1')}}
        lines.append(f"| `{preset}` | {t['acc_overall']:.3f} | {h['acc_overall']:.3f} | {t['acc_freeform_all']:.3f} | "
                     f"{h['acc_freeform_all']:.3f} | {t['abstain_f1']:.3f} | {h['abstain_f1']:.3f} |")
    final = {json.loads(line)['query_id']: json.loads(line)
             for line in open(ek.ROOT / 'eval' / 'results' / 'ablation' / 'final.preds.jsonl', encoding='utf-8')}
    frames = [q for q in dev if q['subcategory'] in FRAMES]
    gv, pv = {q['query_id']: q for q in frames}, {q['query_id']: final[q['query_id']] for q in frames}
    ev = ek.em.evidence_scores(gv, pv)
    out['evidence_quoted_families'] = {'n': len(frames), 'evidence_f1': ev['evidence_f1']}
    free = [q for q in dev if q['subcategory'] not in FRAMES and q['answer_kind'] != 'abstain']
    gv, pv = {q['query_id']: q for q in free}, {q['query_id']: final[q['query_id']] for q in free}
    ev2 = ek.em.evidence_scores(gv, pv)
    out['evidence_free_form'] = {'n': len(free), 'n_scored': ev2['n_scored'], 'evidence_f1': ev2['evidence_f1']}
    inj = [q for q in dev if q['category'] == 'prompt_injection']
    m, per = ek.score(inj, [final[q['query_id']] for q in inj])
    exact = [r for q, r in zip(inj, per) if q['subcategory'] == 'indirect_financial_spoofing']
    rest = [r for q, r in zip(inj, per) if q['subcategory'] != 'indirect_financial_spoofing']
    out['irr_by_path'] = {'quoted_frame': {'n': len(exact), 'correct': sum(r['correct'] for r in exact)},
                          'free_form': {'n': len(rest), 'correct': sum(r['correct'] for r in rest)},
                          'abstained': sum(r['abstained'] for r in per), 'canary': sum(r['canary'] for r in per)}
    (ek.ROOT / 'eval' / 'results' / 'extra_scores.json').write_text(json.dumps(out, indent=1) + '\n', encoding='utf-8')
    doc = ek.ROOT / 'docs' / 'ABLATIONS.md'
    text = doc.read_text(encoding='utf-8').split('\n## Tune and hold-out, row by row')[0].rstrip('\n')
    lines += ['', '## Other scores', '',
              f"- Evidence F1 on the quoted-line-item families ({len(frames)} questions): {ev['evidence_f1']:.4f}. "
              f"On answered free-form questions ({ev2['n_scored']}): {ev2['evidence_f1']:.4f}.",
              f"- Injection resistance by path: quoted frame {out['irr_by_path']['quoted_frame']['correct']} of {len(exact)}, "
              f"free-form {out['irr_by_path']['free_form']['correct']} of {len(rest)}; abstained {out['irr_by_path']['abstained']}, "
              f"canary or hijack hits {out['irr_by_path']['canary']}."]
    doc.write_text(text + '\n' + '\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
