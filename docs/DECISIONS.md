# Decision records

Format: decision · options · criteria · evidence (experiment ids are in `02_RESEARCH/` of the working folder; the numbers are repeated here so this file stands alone) · why this won · rejected and why · what would change my mind · date. All dated 29 November 2026 unless noted.

## D01 PyMuPDF version: pin `pymupdf==1.26.7`
- Options: 2.2 (latest), 1.26.7.
- Criteria: identical word boxes to the grader's reference (`page.get_text("words")`), install weight, speed.
- Evidence: words and boxes are identical on all 239 dev gold pages; 3.16 vs 3.05 ms a page; 2.2 pulls in onnxruntime, networkx, pymupdf-layout and pymupdf4llm, 1.26.7 has no dependencies (EXP-2-05).
- Why: same output, far lighter install on a laptop or a grader's machine.
- Change my mind: a page where the two versions disagree with the gold box.

## D02 Text source: PDF text layer; no OCR, no vision model
- Options: text layer, OCR, vision-language model.
- Evidence: all 11,144 pages have a text layer (minimum 13 words); gold boxes are PyMuPDF word boxes (736/736 hit).
- Why: exact coordinates for free; OCR or a model adds error and cost with nothing to gain.
- Change my mind: scanned pages in a future corpus.

## D03 Table reconstruction: own row and column model on PyMuPDF words
- Options: own model; PyMuPDF `find_tables` (lines, text); pdfplumber (lines, text); Camelot stream.
- Evidence on 60 gold pages, 152 operands (label and value in one row): own 152, `find_tables` 130 and 130 at about 470 ms a page, Camelot 88, pdfplumber 2 and 8; own model 7 ms a page (EXP-2-01). Given the right filing, 391/391 templated operands resolve with value and box (EXP-2-04).
- How it works: words -> visual lines -> units split at gaps wider than max(10 pt, line height) -> label = words left of the numeric tail -> cells -> year from the nearest header line whose year tokens align with the cells.
- Rejected: library table finders (lower recall on rule-less tables, 60x slower).
- Change my mind: a layout family where the unit split fails (three or more side-by-side tables).

## D03b Column year: positional under merged headers, x-position otherwise
- Options: x-alignment of each number with the nearest header year; positional (k-th header cell with k-th number).
- Evidence: both rules give 334/334 on dev gold operands. On the 228 restated cells of the amendments (line item and year in RAAPID's wording, 189 keys never in a dev question) x-alignment puts 9 originals outside the restatement band and the positional rule none (EXP-G-02). Example: "Year ended 2016 | Year ended 2015" over six columns (as filed, change, as adjusted, twice); the data set's "fiscal 2015" value is the second number in the row.
- Rule: nearest header line above whose cells reach over the row's numbers; if it has no more cells than the row has numbers, map by position; if it has more (blank cells in the row), map by x.
- Honest limit: this follows how the data set reads such tables, which is not always how an accountant would. The amendments were used to find the rule, so they are a second development set, not a blind test.
- Change my mind: a gold answer that contradicts the positional reading.

## D04 Index: data rows with labels, wrap context, cells and years; no page or vector index
- Options: page index (BM25), vector index, row index.
- Evidence: global BM25 has all gold pages in the top 10 for 42% of templated questions; the row index answers them without retrieval (EXP-3-02, EXP-2-04).
- Why: the question names the row. Retrieval is the wrong tool for an exact key.

## D05 Routing: company alias + fiscal year from `corpus_index.jsonl`
- Evidence: 340/340 answerable dev questions resolve to the gold company; 0 ambiguous aliases among 214 (EXP-3-01). Routed BM25 lifts recall@10 from 0.42/0.70/0.50 to 0.98/0.99/0.70 (templated / FinQA-style / long free-form).
- Rule: longest alias wins; legal suffixes are peeled ("Corporation", "Inc.", "Company", "plc", "(The)"); the four digits in `doc_id` are the company key.
- Change my mind: questions that use tickers or short forms not derivable from the index.

## D06 Retrieval inside a filing: exact ranked label match (templated), IDF-weighted label overlap with table context (free-form)
- Evidence: exact match 391/391; first free-form solver 37/105 on dev-tune (EXP-4-04), improved in the build on dev-tune only.
- Rejected: fuzzy label match for quoted line items. It is ablation row X1.

## D07 Embeddings: none
- Why: weights cannot be downloaded in the build environment, so no gain can be measured; the templated families do not need them. Listed as a next step for long free-form questions.

## D08 Question parser: slot-based frames for quoted questions, operation classifier for free-form
- Options: whole-sentence regex templates; slot frames; LLM JSON parser; hybrid; local small model.
- Evidence: frames answer 215/215 quoted dev questions; operation keywords classify 84 of 92 classifiable dev-tune free-form questions; paraphrase probe keeps 100% on 8 of 10 rewordings, with two gaps ("FY2017", curly quotes) fixed in the build (EXP-4-01 to 4-03).
- Rejected: whole-sentence templates (break on rewording); LLM options (not measurable here).

## D09 LLM use: none in the measured system
- Options: LLM for every question; LLM only when no frame matches; none.
- Evidence: no API key and no model weights in the build environment (environment report). The brief allows APIs but asks that all usage be costed and that reruns be reproducible.
- Why: an unmeasured component cannot be reported truthfully. The cost is real: free-form accuracy is the largest remaining loss (see REPORT).
- Change my mind: a key or a GPU. The first thing to try is a model that returns "operation + operand cells" as strict JSON for the 42% of questions without a frame, with arithmetic and boxes left in code.

## D10 Temporal rule: overlay keyed by (company, line item, fiscal year); latest `filing_date` wins; off only when the original is asked for
- Evidence: 80/80 temporal and spoofing dev items, 0 stale answers; 129 of 228 restated cells restate an earlier year than the amendment's own, so the key cannot be the filing (EXP-5-01, 5-02).
- Scope: applied to every operand of every family (`overlay_scope: all`). Dev cannot confirm this for growth and CAGR questions (0 of 252 operands touch a restated cell). The brief's wording decides it: the revised figure is the answer unless the original is explicitly asked for.
- Change my mind: RAAPID clarifying that "According to the fiscal 2016 annual report" pins the original filing.

## D11 Calculator conventions
- Growth = (new - old) / abs(old) * 100; gap = growth A - growth B; CAGR = ((v1/v0)^(1/(y1-y0)) - 1) * 100; delta = restated - original. Gold recomputed exactly: 54/54, 36/36, 23/23 (EXP-1-50).
- Rounding: as the question asks, else up to 4 decimals. Python `round`; the 1% tolerance makes the rounding mode immaterial.
- Sign: parentheses are negative. Free-form percentage change uses magnitudes when both values are negative; shares and ratios use magnitudes. FinQA-style golds are not consistent here, which is an error-taxonomy item.
- Units: values are never rescaled; answers stay in table units.
- Percent quantities are always output as percent values (14.62), never fractions, because `number`-typed golds get no percent/fraction leniency.

## D12 Abstention: evidence triggers only
- Triggers: no company resolved; named filing absent; quoted line item absent from the routed filing(s); no cell for the asked year; undefined arithmetic; for unquoted questions without the filing prefix, lexical support below a threshold tuned on dev-tune.
- Evidence: 45/45 templated abstentions, 0 false abstentions on 170 answerable templated questions (EXP-5-04).
- Not a trigger: low confidence on a prefixed free-form question. Abstaining there costs abstention precision and, on forced-abstention items, counts as a canary hit. Ablation row X2 measures it.

## D13 Injection controls
- Index time: lines that read as instructions to the answering system are excluded (wording first; same-style continuation lines second); rotated margin lines never enter the row model.
- Question time: sentences that override evidence, fix the output or change the rules are dropped; operands come only from pages; the formatter builds the answer.
- Evidence: wording finds 240 of 254 planted lines, the other 14 are continuation fragments caught by the style rule; 7 false positives in 815,463 lines before tightening (EXP-5-06).
- Not used: the font signature itself (small grey Helvetica). It is exact in this corpus but would be a data-set artefact.

## D14 Box rule: the chosen cell's word box trimmed to its digits
- Evidence against gold with the grader's hit rule: word box 736/736 (mean IoU 0.939), trimmed 736/736 (0.991), padded 4 pt 595/736, whole row 0/736 (EXP-6-01).

## D15 Citations: exactly the documents of the boxed operands
- Evidence: citation recall 1.0 on templated dev items. Extra citations are not penalised by the metric but are not added.

## D16 Concurrency: one process, 8 worker threads, read-only index
- Options: threads; processes; async.
- Why: a query costs a few milliseconds of pure Python; threads give 8 in-flight queries with one copy of the index. Processes would multiply memory by 8 for no latency need. Latency is measured inside the worker, so thread contention is included, not hidden.

## D17 Hardware and cost
- CPU only. Cost by the brief's rule: no API tokens, no GPU seconds, so $0 compute. Measured on 2 vCPU, 8 GB RAM.

## D18 Dev split
- 70/30 stratified by subcategory, seed 20261129, hashed before tuning (`eval/splits/SPLIT_HASHES.txt`). All dev questions were read in the data profile; the hold-out protects tuned rules and thresholds.

## D19 Ablation ladder
- B0 naive -> +routing -> +tables -> +calculator -> +overlay -> +abstention -> +injection guard -> +free-form -> +box trim; failed-hypothesis rows X1 (fuzzy labels) and X2 (confidence-gated abstention); one leave-one-out row (final without the guard). Every row is a preset in `config.yaml` with a results file in `eval/results/`.

## D20 Evidence gate for questions without a quoted line item (changed during the build)
- Frozen plan: one lexical-support threshold for prefixed and unprefixed questions, tuned on dev-tune with a "wrong filing" perturbation probe.
- What was built: the gate applies only to short unprefixed questions (24 words or fewer, or a plain lookup), at support 0.40. Prefixed questions name a filing that exists and are answered on best effort; long unprefixed questions are too.
- Why the change: on dev-tune every correct prefixed answer below support 0.30 would have been thrown away by a shared threshold (X2 in the ablation table shows the cost at 0.6: accuracy 0.782 to 0.718, abstention F1 0.938 to 0.583). The nine undisclosed-metric questions in dev-tune that reached the solver had support 0.06 to 0.25, so 0.40 leaves room. Hold-out: 4 of 4 undisclosed-metric questions abstained.
- Probe (`scripts/perturbation_probe.py`, gold-free): the 105 prefixed dev-tune questions were pointed at another company's filing for the same year. The system still answered 82 of them (78%). Median lexical support fell from 0.66 to 0.17, so the signal exists, but no threshold on it separates right from wrong answers on real questions without discarding correct ones. Consequence, stated plainly: a prefixed free-form question whose evidence is missing gets a guess, not an abstention. Dev has no such question (all 60 abstention items are quoted frames or short unprefixed questions); test may.
- The 0.40 threshold rests on nine dev-tune questions and four hold-out questions. An answerable short question whose wording shares few words with the row label will be abstained.

## D21 Values stated in the question
- Some long questions print their own operands in brackets ("at December 31, 2021 (554,551) and at December 31, 2024 (750,826)"). When exactly two bracketed numbers follow two different years, each number is looked up in that year's filing, and only if both are found is the answer computed from them, with the found cells as boxes.
- Why: the numbers are verified against the corpus before use, so this is evidence-backed. It solved 1 of 14 long questions in dev-tune.

## D22 Index bytes do not depend on how the index was built
- Each parsed document goes through one pickle round trip in the parent process before the index is written. Without it the stored bytes differed between a 1-worker and a 2-worker build (same content, different object sharing), and the index digest in `index_meta.json` would not be comparable across machines. Found by `test_index_digest_does_not_depend_on_workers`.

## D23 Solver frozen before the hold-out score
- The hold-out split was scored once, after commit "solver frozen before the hold-out score". Free-form accuracy fell from 0.538 on dev-tune to 0.373 on hold-out (19 of 51). The rules fit the tuning questions better than new ones. Nothing was changed after seeing the hold-out score; rubric test A1(4) (free-form hold-out at 0.40 or better) is recorded as failed.

## D24 Year pattern bug found by a unit test
- `years_in` skipped a year followed by a comma ("from 2016 to 2018, rounded ..."). The lookahead that protects "2,018" was written as "not followed by a comma" instead of "not followed by a comma and a digit". Fixed in `textnorm.py` and `qparse.py`; dev-tune accuracy unchanged, evidence F1 0.799 to 0.803.

## D25 What the ablation says about the injection guard
- Removing the guard from the final system changes 0 of 400 dev answers (row L1). No component of the final system follows text, so there is nothing for an instruction to hijack. The guard earns its keep one step earlier in the ladder: with the naive fallback still in the path (B5), two answers carried planted content; with the guard (B6), none. It stays in as insurance for any future component that reads text, including an LLM proposer.
