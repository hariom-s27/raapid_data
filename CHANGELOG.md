# Changelog

## 1.0.0 (2026-11-29)
- Page model (rows, year columns, wrap context), amendment overlay, deterministic calculator, evidence-only abstention,
  injection guard, rule solver for free-form questions, batch runner at 8 worker threads, command line.
- Fixed during the build (each is now covered by a test):
  - numbers: a character-class range swallowed digits ("30" parsed as 0);
  - years: a year followed by a comma was skipped;
  - index: stored bytes depended on the number of build workers;
  - guard: seven false positives on ordinary filing text.
- See `docs/DECISIONS.md` for every design decision and `docs/ABLATIONS.md` for what each part is worth.
