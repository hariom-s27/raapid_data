# Standing rules

- Tune only on eval/splits/dev_tune.jsonl; score eval/splits/dev_holdout.jsonl once per frozen version; never read question text in data/test.jsonl.
- Never modify tools/ (RAAPID's metric code).
- No company names, question ids or answers hard-coded in finrag/; tests/test_no_leak.py must pass.
- Every change: run full pytest, tools/evaluate_dev.py, and add an ablation row; report hold-out next to tune.
- Answers must be identical across PYTHONHASHSEED values and worker counts.
- Never weaken a test; fix bugs with a failing test first.
- REPORT.md must stay <=900 words by `wc -w`.
