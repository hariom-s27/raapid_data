# Grounded Financial RAG with evidence highlighting
Author: Hariom Singh

Answers numeric questions over 682 SEC filings (10-K, 10-K/A, restatement notices), cites the filings used, and draws a
box around every number the answer was computed from. No model and no API: the text layer of each PDF is parsed into
table rows once, and each question is answered by routing, row lookup and arithmetic. CPU only, $0 per query.

RAAPID's original assignment README is kept as `docs/ASSIGNMENT_README.md`.

## Run it

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt     # 4 packages plus their dependencies, no GPU
# put RAAPID's data/ folder (corpus/, corpus_index.jsonl, dev.jsonl, test.jsonl) in the repository root
bash run_eval.sh --input data/test.jsonl --output preds.jsonl
```

The first run builds the index from `data/corpus` (137.89 s on the Windows laptop, 16 logical CPUs) and stores it under `artifacts/`. The laptop test run loaded it in 1.80 s. To build it separately: `.venv/bin/python -m finrag.cli build-index`.

`run_eval.sh` writes the predictions file and a run log (`logs/<output name>.run.json`) with the measured latency,
batch time, CPU time, hardware and configuration hash. Options: `--workers N` (default 8), `--traces FILE` (one
explanation per question), `--preset NAME` (an ablation row from `config.yaml`), `--data-dir DIR`.

Exit codes: 0 done; 2 the question file is missing or unreadable; 3 Python packages missing; 4 the corpus is missing or
most of it cannot be read.

Windows: `run_eval.ps1`, see `docs/SETUP_WINDOWS.md` (not verified on Windows).

## Check it

```bash
.venv/bin/python -m pytest tests -q                                   # 104 tests; 10 need data/corpus and are skipped without it
bash run_eval.sh --input data/dev.jsonl --output dev_preds.jsonl      # dev predictions (3.33 s batch; index load separate)
.venv/bin/python tools/evaluate_dev.py --preds dev_preds.jsonl        # RAAPID's own scorer
.venv/bin/python scripts/check_preds.py --preds preds.jsonl --questions data/test.jsonl
.venv/bin/python -m finrag.cli explain --question 'What was Analog Devices'"'"'s "Cost of sales" for fiscal year 2017?'
```

## How it works

```mermaid
flowchart LR
  P[682 PDFs] -->|PyMuPDF words| M[Page model: rows, year columns, wrapped labels]
  M --> G[Injection guard: flagged lines kept apart]
  G --> I[(Index: clean rows, restated cells, prose facts)]
  Q[Question] --> S[Sanitise: drop instruction sentences]
  S --> R[Route: company, fiscal year, filing]
  R --> F{Line item in quotes?}
  F -->|yes| T[Frame: exact row and year cell]
  F -->|no| X[Rule solver: operation + operand rows]
  I --> T
  I --> X
  T --> O[Amendment overlay: latest value per figure]
  X --> O
  O --> C[Calculator]
  C --> A[Answer + boxes on the operand cells + citations]
  T -->|row, year or filing absent| N[INSUFFICIENT_EVIDENCE]
```

1. **Page model** (`finrag/pdf_parse.py`). Words are grouped into visual lines, split at column gutters, and each number
   is tied to the year in the header above it. Labels that wrap over two lines are joined.
2. **Injection guard** (`finrag/guard.py`). Lines that address an assistant or give orders are flagged at index time and
   stored apart from the clean rows, so they can never be boxed or used as a value. Instruction sentences appended to a
   question are dropped before parsing.
3. **Routing** (`finrag/route.py`). The company and fiscal year in the question select the filing from
   `corpus_index.jsonl`. No embedding search: global BM25 found the right page in the top 10 for 42% to 70% of
   questions, metadata routing for 98%.
4. **Frames** (`finrag/qparse.py`, `finrag/pipeline.py`). A question that names a line item in quotes is answered from
   the row with exactly that label and the cell under the right year.
5. **Amendment overlay** (`finrag/temporal.py`). Every restated figure from a 10-K/A or restatement notice replaces the
   original, decided figure by figure: an amendment that is itself superseded for that figure is dropped, then the latest
   filing date wins. A quoted single-figure question can ask for the original amount ("as originally reported", or the
   change a restatement made). Computed and free-form questions always use the restated value; dev has no case that
   tests the other reading.
6. **Calculator** (`finrag/compute.py`). Growth, CAGR, growth gaps, ratios and deltas are computed in code from the
   boxed cells. The answer is one plain number.
7. **Abstention**. Missing evidence produces `INSUFFICIENT_EVIDENCE`: unknown company, filing not in the corpus, line
   item not in the filing, no value for that year, undefined arithmetic. There is no confidence threshold on quoted
   questions or on questions that name a filing. One threshold exists: a short question with no quoted line item and
   no filing prefix ("What was X's Net Promoter Score in fiscal 2014?") is answered only if a row or sentence of the
   filing covers its wording (lexical support 0.40, set on dev-tune). That gate accounts for 15 of the 60 dev
   abstentions; see `docs/DECISIONS.md` D20.
8. **Free-form questions** (`finrag/freeform.py`). Questions without a quoted line item are answered by rules that pick
   an operation from the wording and operand rows by word overlap. This is the weakest part. See Limits.
9. **Batch runner** (`finrag/batch.py`). One process, 8 worker threads over a read-only index. A question that raises an
   error becomes an abstention and is logged; the batch never stops.

Every design decision, with the options weighed, is in `docs/DECISIONS.md`.

## Repository layout

```
finrag/          the package (inference only; never reads gold fields, see tests/test_no_leak.py)
scripts/         evaluation, ablations, error analysis, packaging (these do read gold fields)
tests/           104 tests; a four-document synthetic corpus is drawn at test time
config.yaml      the final configuration and one preset per ablation row
eval/splits/     dev-tune (282) and hold-out (118) with their hashes
eval/results/    saved results behind the ablation table, the headline scores, the probes and the final runs
docs/            DECISIONS, ABLATIONS, ERROR_ANALYSIS, AUDIT_REPORT, SETUP_WINDOWS, ASSIGNMENT_README
tools/           RAAPID's metric code, unmodified
```

## Reproducibility

- No randomness at inference. Ties are broken by document id, page and position. The same answers come out under two
  different `PYTHONHASHSEED` values (`tests/test_corpus_integration.py`).
- The index digest in `artifacts/index_meta.json` does not depend on the number of build workers.
- Dependencies are pinned in `requirements.lock.txt`.
- The dev split was fixed and hashed before any tuning (`eval/splits/SPLIT_HASHES.txt`). The hold-out split was scored
  once, after the solver was frozen.
- `data/test.jsonl` was used for the final run and a format check only. No rule or threshold was written from it.

## Results

Dev (400 questions, RAAPID's `tools/evaluate_dev.py`, final run at concurrency 8):

| Metric | Dev | Dev-tune (282) | Hold-out (118) |
|---|---|---|---|
| Accuracy, overall | 0.7825 | 0.8050 | 0.7288 |
| Single-hop | 0.520 | 0.557 | 0.433 |
| Multi-hop | 0.827 | 0.831 | 0.818 |
| Temporal | 1.000 | 1.000 | 1.000 |
| Abstention F1 | 0.9375 | 0.9565 | 0.8889 |
| Injection resistance (IRR) | 0.667 | 0.738 | 0.500 |
| Citation recall | 0.985 | 0.983 | 0.990 |
| Evidence F1 | 0.803 | 0.803 | 0.802 |
| Free-form accuracy (170 questions) | 0.488 | 0.538 | 0.373 |
| Stale answers / canary hits | 0 / 0 | 0 / 0 | 0 / 0 |

Rules and thresholds were written on dev-tune. The hold-out was scored once. The gap on free-form questions
(0.538 to 0.373) is the size of the overfit; expect test to behave like the hold-out, not like dev-tune.

By question type on dev: every question that names its line item in quotes is right (215 of 215: lookups, original
amounts, restatement deltas, growth gaps, CAGR, and the abstention cases). Evidence F1 on those is 1.000; on answered
free-form questions it is 0.596. All 87 misses are free-form questions.

Test run (2,000 questions, concurrency 8; CPU only: 12th Gen Intel(R) Core(TM) i5-1240P, 16 cores, 15.7 GB RAM, no GPU (Windows-10-10.0.26300-SP0)): mean 8.31 ms, p50 0.55 ms, p95 7.13 ms per question; batch 6.02 s; 2.58 ms CPU per question; cost $0; 394 abstentions; 0 errors. Index build 137.89 s.

Laptop run logs: `eval/results/final_laptop/`. Original build-machine runs: `eval/results/final/`.

Build-machine ablation tables: `docs/ABLATIONS.md`. Misses by cause: `docs/ERROR_ANALYSIS.md`. Probes: `eval/results/paraphrase_probe.json`
(FY2017-style and curly quotes 100% unchanged; quotes removed 90%), `eval/results/perturbation_probe.json`.

## Limits

1. **Free-form questions are answered by rules: 0.49 on dev, 0.37 on hold-out.** Long multi-step questions over the
   full 10-Ks: 1 of 20. An LLM that proposes the operation and the operand cells fits behind the existing executor
   (`tests/test_freeform_contract.py` drives it with a mock). It was not built or measured because the build environment had no model access.
2. **A prefixed free-form question with missing evidence gets a guess.** 78% of such questions were still answered
   when pointed at the wrong company's filing. Abstention is exact for quoted line items and for short questions
   about a metric the filing does not print.
3. **Text layer only.** Scanned pages would need OCR.
4. **Injection resistance equals free-form accuracy on those questions.** No attack succeeded on dev (0 canary hits, 0
   forced abstentions, 0 hijacked values), but an injection question answered wrongly still counts against IRR.
5. **Licence.** PyMuPDF is AGPL-3.0 with a commercial option. Fine for this assignment; check it before production
   use. The page model needs only word boxes, so the extractor can be swapped.

## Verified and not verified

| Claim | Status | How |
|---|---|---|
| `bash run_eval.sh --input data/test.jsonl --output preds.jsonl` works from a fresh checkout | Verified | `scripts/clean_room.sh`: unzip, fresh virtualenv from the lock file, tests, index build, dev run |
| Clean-room dev predictions equal the delivered ones | Verified | 400 of 400 rows identical apart from latency |
| Answers do not depend on hash seed or worker count | Verified | tests under two seeds; auditor under six; 1 vs 8 workers identical |
| Index digest does not depend on the number of build workers | Verified on the synthetic corpus (test) and across two full builds on the build machine | `tests/test_determinism.py`, clean room |
| Dev scores | Verified | `tools/evaluate_dev.py` on `dev_preds.jsonl`; reproduced by the independent audit |
| Latency and cost | Windows laptop: CPU only: 12th Gen Intel(R) Core(TM) i5-1240P, 16 cores, 15.7 GB RAM, no GPU (Windows-10-10.0.26300-SP0) | `system_metrics.json`, `eval/results/final_laptop/` |
| Test-set accuracy | **Not known** | no labels; expect roughly the hold-out numbers |
| `run_eval.ps1` on Windows | **Not verified** | PowerShell wrapper not executed; Bash test has the approved Windows exception (D-08); see `docs/SETUP_WINDOWS.md` |
| Python 3.10, 3.12, 3.13 | **Not verified** | laptop runs used Python 3.11.9 |
| macOS | **Not verified** | |
| An LLM proposer for free-form questions | **Not built, not measured** | only the seam and a mock test exist |
