# Ablations

Written by `scripts/ablate.py` from `eval/results/ablation/*.json`. All 400 dev questions, RAAPID's metric code,
batch runner at 8 workers. Latency is per question, wall clock, inside the batch. Cost is $0 on every row: no model
and no API call, CPU only. Dev includes the 118 hold-out questions; the split scores are in `README.md`.

| Step | overall | single | multi | temporal | abst F1 | IRR | evid F1 | stale | canary | mean ms | p95 ms | cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `B0_naive` BM25 over all pages, first number on the best line | 0.077 | 0.000 | 0.009 | 0.286 | 0.000 | 0.167 | 0.201 | 14 | 2 | 451.5 | 798.4 | $0 |
| `B1_routing` + route by company and fiscal year (metadata) | 0.058 | 0.000 | 0.000 | 0.200 | 0.000 | 0.150 | 0.218 | 14 | 3 | 89.0 | 199.6 | $0 |
| `B2_tables` + page model: rows, year columns, quoted line items | 0.058 | 0.000 | 0.000 | 0.329 | 0.000 | 0.000 | 0.455 | 24 | 12 | 114.3 | 243.5 | $0 |
| `B3_calculator` + deterministic calculator (growth, CAGR, gaps) | 0.282 | 0.000 | 0.818 | 0.329 | 0.000 | 0.000 | 0.455 | 24 | 12 | 117.1 | 215.0 | $0 |
| `B4_overlay` + amendment overlay (latest value per figure) | 0.425 | 0.000 | 0.818 | 1.000 | 0.000 | 0.167 | 0.578 | 0 | 2 | 100.9 | 191.2 | $0 |
| `B5_abstention` + evidence-only abstention | 0.537 | 0.000 | 0.818 | 1.000 | 0.818 | 0.167 | 0.584 | 0 | 2 | 92.0 | 178.9 | $0 |
| `B6_injection_guard` + injection guard (planted lines, question suffixes) | 0.537 | 0.000 | 0.818 | 1.000 | 0.818 | 0.167 | 0.584 | 0 | 0 | 99.1 | 162.6 | $0 |
| `B7_freeform` + rule solver for free-form questions | 0.782 | 0.520 | 0.827 | 1.000 | 0.938 | 0.667 | 0.803 | 0 | 0 | 33.1 | 96.8 | $0 |
| `final` + boxes trimmed to the digits (final system) | 0.782 | 0.520 | 0.827 | 1.000 | 0.938 | 0.667 | 0.803 | 0 | 0 | 30.3 | 80.1 | $0 |
| |  |  |  |  |  |  |  |  |  |  |  |  |
| `X1_fuzzy_labels` failed hypothesis: fuzzy line-item matching (token overlap 0.6) | 0.782 | 0.520 | 0.827 | 1.000 | 0.945 | 0.667 | 0.800 | 0 | 0 | 36.7 | 81.0 | $0 |
| `X2_confidence_gate` failed hypothesis: abstain below a lexical-confidence score of 0.6 | 0.718 | 0.330 | 0.827 | 1.000 | 0.583 | 0.550 | 0.923 | 0 | 9 | 32.1 | 67.5 | $0 |
| `L1_no_guard` final minus the injection guard | 0.782 | 0.520 | 0.827 | 1.000 | 0.938 | 0.667 | 0.803 | 0 | 0 | 11.0 | 17.2 | $0 |
| `L2_no_frames` final minus quoted line-item frames (free-form solver for everything) | 0.345 | 0.520 | 0.009 | 0.071 | 0.526 | 0.583 | 0.567 | 0 | 0 | 41.6 | 119.4 | $0 |
| `L3_overlay_lookups_only` final with the overlay applied to lookups only | 0.782 | 0.520 | 0.827 | 1.000 | 0.938 | 0.667 | 0.803 | 0 | 0 | 37.0 | 74.0 | $0 |

## Tune and hold-out, row by row

From the same saved predictions. Dev-tune has 282 questions, hold-out 118. Rules and thresholds were written on
dev-tune only; the hold-out was scored once for the final row before these rows were computed.

| Preset | tune overall | hold-out overall | tune free-form | hold-out free-form | tune abst F1 | hold-out abst F1 |
|---|---|---|---|---|---|---|
| `B0_naive` | 0.085 | 0.059 | 0.000 | 0.000 | 0.000 | 0.000 |
| `B1_routing` | 0.060 | 0.051 | 0.000 | 0.000 | 0.000 | 0.000 |
| `B2_tables` | 0.057 | 0.059 | 0.000 | 0.000 | 0.000 | 0.000 |
| `B3_calculator` | 0.280 | 0.288 | 0.000 | 0.000 | 0.000 | 0.000 |
| `B4_overlay` | 0.422 | 0.432 | 0.000 | 0.000 | 0.000 | 0.000 |
| `B5_abstention` | 0.539 | 0.534 | 0.000 | 0.000 | 0.835 | 0.774 |
| `B6_injection_guard` | 0.539 | 0.534 | 0.000 | 0.000 | 0.835 | 0.774 |
| `B7_freeform` | 0.805 | 0.729 | 0.538 | 0.373 | 0.957 | 0.889 |
| `final` | 0.805 | 0.729 | 0.538 | 0.373 | 0.957 | 0.889 |
| `X1_fuzzy_labels` | 0.805 | 0.729 | 0.538 | 0.373 | 0.967 | 0.889 |
| `X2_confidence_gate` | 0.738 | 0.669 | 0.378 | 0.235 | 0.599 | 0.542 |
| `L1_no_guard` | 0.805 | 0.729 | 0.538 | 0.373 | 0.957 | 0.889 |
| `L2_no_frames` | 0.365 | 0.297 | 0.538 | 0.373 | 0.535 | 0.500 |
| `L3_overlay_lookups_only` | 0.805 | 0.729 | 0.538 | 0.373 | 0.957 | 0.889 |

## Other scores

- Evidence F1 on the quoted-line-item families (170 questions): 1.0000. On answered free-form questions (162): 0.5959.
- Injection resistance by path: quoted frame 10 of 10, free-form 30 of 50; abstained 0, canary or hijack hits 0.
