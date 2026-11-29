# Grounded Financial RAG: technical report
Author: Hariom Singh

PDF text is parsed once into table rows. Routing, row lookup and arithmetic answer questions. No model, no API, CPU only.

## Architecture

```
PDF text layer -> page model (rows, year columns) -> guard (flagged lines set apart) -> index
question -> drop instruction sentences -> route by company and year
  line item in quotes -> exact row, year cell --+
  no quotes -> rule solver ---------------------+-> amendment overlay -> calculator -> number, boxes, citations
  evidence absent -> INSUFFICIENT_EVIDENCE
```

## Trade-offs

**Accuracy.** Answers must match within 1%, so no number is generated: values are read from cells and computed in code. 54% of dev names its line item in quotes; an exact-label lookup gets all 215 right. Retrieval is metadata routing, because questions name company and year: BM25 inside the routed filings puts the gold page in its top 10 for 98% of quoted and 70% of long questions; over the whole corpus, 42% and 50% (docs/DECISIONS.md). Restated figures replace originals, keyed by company, line item and year. Only a quoted single-figure question can ask for the original; computed and free-form questions always use the restated value.

**Latency.** 8.31 ms mean, 7.13 ms p95 over 2,000 test questions at concurrency 8 on a Windows laptop (16 logical CPUs, 15.7 GB RAM, CPU only). A few slow questions (max 1.18 s) raise the mean above p95. Batch: 6.02 s; CPU: 2.58 ms/question. Index build: 137.89 s, once.

Laptop logs: `eval/results/final_laptop/`; build-machine runs: `eval/results/final/`.

**Cost.** $0: no tokens, no GPU seconds.

**Limitation.** The build environment had no model access, so free-form questions use rules: the weakest point. An LLM proposer fits behind the same executor (tests/test_freeform_contract.py); not built, not measured.

## Ablations

400 dev questions, measured on the build machine at 8 workers.

Step | single | multi | temporal | abstain F1 | IRR | mean ms | p95 ms | cost
---|---|---|---|---|---|---|---|---
B0 BM25 baseline | 0.000 | 0.009 | 0.286 | 0.000 | 0.167 | 451.5 | 798.4 | $0
B1 +routing | 0.000 | 0.000 | 0.200 | 0.000 | 0.150 | 89.0 | 199.6 | $0
B2 +tables | 0.000 | 0.000 | 0.329 | 0.000 | 0.000 | 114.3 | 243.5 | $0
B3 +calculator | 0.000 | 0.818 | 0.329 | 0.000 | 0.000 | 117.1 | 215.0 | $0
B4 +overlay | 0.000 | 0.818 | 1.000 | 0.000 | 0.167 | 100.9 | 191.2 | $0
B5 +abstention | 0.000 | 0.818 | 1.000 | 0.818 | 0.167 | 92.0 | 178.9 | $0
B6 +guard | 0.000 | 0.818 | 1.000 | 0.818 | 0.167 | 99.1 | 162.6 | $0
B7 +free-form | 0.520 | 0.827 | 1.000 | 0.938 | 0.667 | 33.1 | 96.8 | $0
Final +box-trim | 0.520 | 0.827 | 1.000 | 0.938 | 0.667 | 30.3 | 80.1 | $0
X1 fuzzy-labels | 0.520 | 0.827 | 1.000 | 0.945 | 0.667 | 36.7 | 81.0 | $0
X2 confidence-gate | 0.330 | 0.827 | 1.000 | 0.583 | 0.550 | 32.1 | 67.5 | $0

Final dev accuracy 0.7825 (dev-tune 0.805, hold-out 0.729). No stale answer, no canary. Removing the guard from the final system changes 0 of 400 answers, because nothing obeys text; it matters at B6 (canary hits 2 to 0).

**Failed hypotheses.**
- X2: abstaining below a lexical-support score would stop wrong free-form answers. It discarded correct ones: single-hop 0.52 to 0.33, abstention F1 0.938 to 0.583, 20 injection items abstained. The gate survives only for short questions with no filing prefix (0.40, set on dev-tune): 15 of the 60 dev abstentions.
- X1: fuzzy label matching would recover paraphrased line items. Accuracy did not move; one abstention became a wrong answer.
- Trimmed boxes: evidence F1 0.8028 before and after.

## Error taxonomy

87 dev misses, all free-form. On dev-tune (55 misses, from traces):
1. **Right page, wrong row, column or operation** (40%). Q_DEV_00016: gold 29.0 / 40.4 = 71.78; answered 1.54 from two other rows of that table.
2. **Wrong page** (22%). Q_DEV_00090: gold 79 / 1,058 = 7.47 on page 6; answered from "Revenue" and a capital ratio on page 2.
3. **Long multi-step questions** (18%). Q_DEV_00011: gold compares 197 and 140 across two filings; answered 61.1 from one stock-performance table. 1 of 20 correct on dev.

Free-form accuracy fell from 0.538 on dev-tune to 0.373 on hold-out: the rules overfit. Injection resistance is 0.667 for that reason: every miss is an ordinary wrong answer, none shows the attack. A prefixed question with missing evidence gets a guess (78% in a wrong-filing probe).

## Evidence highlighting

Boxes come from the PDF text layer: each operand is a PyMuPDF word box trimmed to its digits. No OCR or layout model. Dev evidence F1 0.803 (precision 0.816, recall 0.799) over 332 answered questions: 1.000 on the 170 quoted questions, 0.596 on the 162 free-form ones. No box on abstention items or injected text.

Wrong box, Q_DEV_00315 (ratio of tons hedged, 2017 to 2018): the answer 1 is right by luck. The solver boxed the price column (81.50, 81.50) because its header, "Price per Ton", matched "tons" and the tonnage column's header was not captured. Gold boxes 120,000; box F1 0.
