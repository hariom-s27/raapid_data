# PROGRESS (resume point)

Tick a box only when its exit criteria have receipts. On "continue", resume from the first unticked box.

## Phase 0
- [x] Unzip, verify layout and hashes, read Problem_Statement.pdf
- [x] State files created, environment probed, run mode chosen (A, LLM off)

## Phase A: data forensics and research
- [x] Loop 1 brief, grader, data profile
- [x] Loop 2 PDF parsing and table reconstruction
- [x] Loop 3 routing and retrieval
- [x] Loop 4 question understanding and calculation
- [x] Loop 5 temporal, abstention, injection
- [x] Loop 6 evidence boxes
- [x] Loop 7 cost, latency, hardware, reproducibility
- [x] Loop 8 evaluation and ablation design
- [x] 11A cross-loop synthesis and rethink

## Gate
- [x] Rubric, architectures scored, critic rounds (4 cycles, cap reached), edge cases, freeze memo, output-format plan

## Phase B: build
- [x] 14.1 splits, fixtures, expectation tests
- [x] Pass 1 data path
- [x] Pass 2 question to operands
- [x] Pass 3 reasoning and safety
- [x] Pass 4 boxes and citations
- [x] Pass 5 pipeline, batch, telemetry
- [x] Pass 6 interfaces
- [x] 14.5 ablation ladder
- [x] 14.6 measure, improve, measure (twice)
- [x] 14.7 final dev and test runs

## Phase C
- [x] Independent audit and fail-first fixes
- [x] Clean-room proof
- [x] REPORT.md and README (three drafts)
- [x] Interview-defence bank

## Phase D
- [x] Missing-piece sweep
- [x] Final audits 1 to 7
- [x] Package and deliver

## Use of data/test.jsonl (complete history)
- Phase 0: line count and key names read (2,000 lines; keys `query_id`, `question`). No question text read.
- Final run: `bash run_eval.sh --input data/test.jsonl --output preds.jsonl`, once, after the audit fixes, at 8 workers.
- Format check: `scripts/check_preds.py --preds preds.jsonl --questions data/test.jsonl` (reads `query_id` only).
- Independent audit: line count only.
- No rule, template or threshold was written from test questions. The abstention rate on test (19.7%) was seen in the
  run log after the final run; nothing was changed afterwards.

## REPORT.md drafts
1. First draft, 827 words: two wrong counts (230 of 230, "88 misses") and an unverified cause for the wrong-box example.
2. Second draft, 837 words: counts corrected from the results files (215 of 215, 87 misses); wrong-box cause checked in the index ("Price per Ton" header).
3. Third draft, 863 words: table and latency regenerated from the post-audit runs; note on thread-timing noise added. `scripts/check_report_numbers.py`: 12 rows, 0 mismatches.
4. Fourth draft, 895 words by `wc -w`: the final review panel counted 1,020 with `wc -w` (the earlier counter had skipped table pipes and arrows). Diagram redrawn in plain text, table without outer pipes, Limits folded into the text; three corrections from the panel applied (scope of "original", scope of the retrieval percentages, the remaining evidence gate) and the error taxonomy given worked examples.
