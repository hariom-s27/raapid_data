"""Every row of the ablation table in REPORT.md must equal the saved results file of its preset, and the headline
numbers in the text must equal the saved final results. Exit code 1 on any difference.

    python scripts/check_report_numbers.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROWS = {'B0': 'B0_naive', 'B1': 'B1_routing', 'B2': 'B2_tables', 'B3': 'B3_calculator', 'B4': 'B4_overlay', 'B5': 'B5_abstention',
        'B6': 'B6_injection_guard', 'B7': 'B7_freeform', 'Final': 'final', 'X1': 'X1_fuzzy_labels', 'X2': 'X2_confidence_gate'}
KEYS = ('acc_single_hop', 'acc_multi_hop', 'acc_temporal', 'abstain_f1', 'irr')


def main():
    text = (ROOT / 'REPORT.md').read_text(encoding='utf-8')
    bad, seen = [], 0
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        tag = cells[0].split()[0] if cells and cells[0] else ''
        if '|' not in line or tag not in ROWS or len(cells) != 9:
            continue
        r = json.loads((ROOT / 'eval' / 'results' / 'ablation' / f'{ROWS[tag]}.json').read_text(encoding='utf-8'))
        want = [f"{r['metrics'][k]:.3f}" for k in KEYS] + [f"{r['latency']['mean_latency_s'] * 1000:.1f}",
                                                             f"{r['latency']['p95_latency_s'] * 1000:.1f}"]
        seen += 1
        if cells[1:8] != want:
            bad.append(f'{tag}: report {cells[1:8]} != results {want}')
        if cells[8] != '$0':
            bad.append(f'{tag}: cost {cells[8]!r} != $0')
    if seen != len(ROWS):
        bad.append(f'expected {len(ROWS)} table rows, found {seen}')
    m = json.loads((ROOT / 'eval' / 'results' / 'ablation' / 'final.json').read_text(encoding='utf-8'))['metrics']
    for label, value in (('Final dev accuracy', f"{m['acc_overall']:.4f}"), ('Dev evidence F1', f"{m['evidence_f1']:.3f}"),
                         ('precision', f"{m['evidence_precision']:.3f}"), ('recall', f"{m['evidence_recall']:.3f}")):
        if not re.search(re.escape(label) + r'\s+' + re.escape(value), text):
            bad.append(f'"{label} {value}" not found in REPORT.md')
    sm = ROOT.parent / '01_SUBMIT_THESE' / 'system_metrics.json'
    if sm.exists():
        s = json.loads(sm.read_text(encoding='utf-8'))
        for value in (f"{s['mean_latency_s'] * 1000:.1f} ms mean", f"{s['p95_latency_s'] * 1000:.1f} ms p95"):
            if value not in text:
                bad.append(f'"{value}" (system_metrics.json) not found in REPORT.md')
    for b in bad:
        print('MISMATCH:', b)
    print(f'{seen} table rows checked, {len(bad)} mismatches')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
