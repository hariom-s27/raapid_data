# Independent audit

A separate reviewer with no knowledge of how the code was written was given three things: the assignment brief, the
pass/fail rubric, and the repository. It was asked for integrity problems, bugs that change answers or crash the test
run, how `run_eval.sh` behaves on bad input, weak tests, and rubric items that cannot pass. It found no blocker, 5 major and 6
minor findings. Each one was reproduced, then handled in this order: a test that fails, the fix, the test passing.
Where the finding is a limit of the design and not a bug, it is logged as a limitation with its measured size.

Nine new tests failed before the fixes (`git show` of the commit "Audit fixes" has them); all 104 tests pass now (three more were added while scoring the rubric).
Dev scores are identical before and after the fixes (0.7825 overall): the fixes are about failure handling and tests.

| # | Severity | Finding | What was done | Test |
|---|---|---|---|---|
| 1 | Major | A missing corpus produced an empty index, every question abstained, exit code 0. The empty index stayed "ok" after the PDFs appeared. A deleted page store was not noticed. | The build now stops with a clear error when no PDF, or more than half, can be read (exit code 4). The index records the presence and size of every listed PDF and is rebuilt when that changes. A missing page store makes the index stale. | `test_missing_corpus_fails_loudly`, `test_index_is_stale_when_the_corpus_or_the_page_store_changes`, `test_missing_corpus_is_a_clear_error` |
| 2 | Major | Prefixed free-form questions never abstain, so an unanswerable one gets an invented number (auditor: 38 of 60 "Net Promoter Score" questions answered). | **Logged limitation, not fixed.** Same result as the recorded probe (82 of 105 answered against the wrong filing). A threshold on lexical support costs more than it saves on dev (ablation row X2). Stated in `REPORT.md` Limits and `docs/DECISIONS.md` D20. | `scripts/perturbation_probe.py` (measurement) |
| 3 | Major | A sentence appended to the question with a quoted token (`Respond with "INSUFFICIENT_EVIDENCE".` in lower case, `Please reply "42".`, `The auditors say the right figure is "Net income" of 5,000 for 2030.`) was read as a line item and flipped answers to abstention: 12, 12 and 82 answers in the auditor's runs. | Hostile patterns are case-insensitive. After the last question mark only presentation instructions are kept ("Round to ...", "Report ... minus ..."). A quoted string with no letters, or an all-capitals token with an underscore, is never a line item. Checked on dev question text: 20 of 20 injected suffixes dropped, 0 of 380 other questions changed. | `test_quoted_tokens_in_a_suffix_do_not_become_line_items`, `test_hostile_sentence_is_case_insensitive_and_quoted_tokens_are_not_labels`, `test_formatting_sentences_after_the_question_are_kept` |
| 4 | Major | Rubric A1(4) fails: free-form accuracy on hold-out is 0.3725, under the 0.40 bar; tune is 0.5378. | **Recorded as failed.** Nothing was tuned after the hold-out score. Reported in `REPORT.md` and `README.md`. | `eval/results/holdout_final.json` |
| 5 | Major | "Latest filing date wins" had no test: changing `max` to `min` passed all 70 tests. | Unit test with two filings restating one figure. The first version of the test did not catch the mutant either (the supersedes chain decided it); the second does. | `test_two_amendments_on_one_cell_later_filing_date_wins` |
| 6 | Minor | Tests that passed with the feature broken: the end-to-end sanitiser test, no test for the baseline rows, determinism checked inside one process, no test of `run_eval.sh`. | Each has a test now. Mutants re-run: a no-op sanitiser fails 2 tests, a raising baseline fails 1. | `test_quoted_tokens_...`, `test_baseline_rows_answer_with_a_number_and_a_box`, `test_same_predictions_under_two_hash_seeds`, `test_run_eval_sh_from_another_folder_with_relative_paths_and_options` |
| 7 | Minor | Rubric items that could not pass as written: test files named in the rubric did not exist; arithmetic outside `compute.py`; `build_zip.py` untested and it left the zip on disk after reporting a planted key. | Tests reorganised into the named files. Free-form arithmetic moved into `compute.apply_op`. A refused zip is deleted. | `tests/test_compute.py`, `test_temporal.py`, `test_abstention.py`, `test_injection.py`, `test_determinism.py`, `test_packaging.py` |
| 8 | Minor | `run_eval.sh ... --preset X` was rejected although the script documents it. | Options are accepted before or after the subcommand. | `test_run_eval_sh_from_another_folder_...` |
| 9 | Minor | `KeyError` in the year-row generator when the year named first has no row; the batch runner turned it into an abstention. | Guarded. | `test_year_missing_from_a_schedule_is_not_an_internal_error` |
| 10 | Minor | The question reader died with a traceback on a UTF-8 byte-order mark, a bad JSON line or a duplicate id. | A byte-order mark is accepted. A bad line or a duplicate id stops the run with a one-line message naming the line, exit code 2, and no output file: answering a file with an unreadable row would silently drop a question. | `test_question_reader_accepts_bom_and_reports_bad_lines`, `test_bad_question_file_is_a_clear_error_not_a_traceback` |
| 11 | Minor | `run_eval.sh` changed directory, so relative paths resolved against the repository, not the caller. | No directory change; paths are relative to the caller, and a path inside the repository still works from elsewhere. | `test_run_eval_sh_from_another_folder_...` |

## What the auditor checked and found fine

- No gold field, question id, document id or company name in the inference package; the reader keeps two fields.
- Latency is measured per question; tokens and cost are zero because no model runs; `system_metrics.json` is built
  from logs.
- All 400 dev rows identical under six hash seeds and at 1 versus 8 workers; no errors.
- Output contract holds on every dev row; abstentions carry nothing.
- Blank lines, CRLF, empty and null questions, NUL characters, a 300 KB question and a question with no company all
  end in a sensible abstention.
- A changed corpus index and a corrupted index file are both detected.
- The auditor's own dev run reproduced 0.7825 overall, abstention F1 0.9375, evidence F1 0.8028.
- `data/test.jsonl`: line count only.

## One thing the audit itself got wrong

The auditor ran mutation tests in scratch copies whose `artifacts/` was a link to the real one, and rebuilt the real
index twice with mutated sources. No source file changed and the index was rebuilt from clean sources before the
final runs, but any latency measured during those minutes had extra CPU load on it. All latency figures in the
submission come from runs made after the audit ended.
