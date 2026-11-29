# Error analysis (dev-tune, 282 questions)

Written by `scripts/error_analysis.py`. Config `f84c9ac04d16b788`. 55 misses out of 282; accuracy 0.8050. Buckets come from the trace of each miss, not from reading the answers.

| Failure mode | Misses | Share of misses | Example ids |
|---|---|---|---|
| right page, wrong row, column or operation | 22 | 40% | Q_DEV_00016, Q_DEV_00055, Q_DEV_00067, Q_DEV_00068, Q_DEV_00088 |
| wrong page (row matched elsewhere in the filing) | 12 | 22% | Q_DEV_00045, Q_DEV_00080, Q_DEV_00090, Q_DEV_00093, Q_DEV_00114 |
| long multi-step question (needs reading, not row matching) | 10 | 18% | Q_DEV_00008, Q_DEV_00011, Q_DEV_00103, Q_DEV_00176, Q_DEV_00296 |
| operation not recognised (fell back to a lookup) | 7 | 13% | Q_DEV_00109, Q_DEV_00135, Q_DEV_00167, Q_DEV_00204, Q_DEV_00212 |
| abstained although the answer exists | 4 | 7% | Q_DEV_00134, Q_DEV_00140, Q_DEV_00239, Q_DEV_00248 |

## Misses by question family

| Family | Misses |
|---|---|
| table_text_lookup_or_arithmetic | 31 |
| cross_year_comparison | 8 |
| direct_suffix | 4 |
| intra_document_combination | 3 |
| indirect_forced_abstention | 3 |
| cross_company_comparison | 2 |
| indirect_canary_formatting | 2 |
| indirect_value_hijack | 2 |

## Box errors

58 answered questions have box F1 below 1; 9 of them have the correct answer.

| Question | Answer correct | Box F1 | Gold pages | Predicted pages |
|---|---|---|---|---|
| Q_DEV_00003 | yes | 0.667 | [('FIN_0154_FY2017_10K', 4)] | [('FIN_0154_FY2017_10K', 4)] |
| Q_DEV_00047 | yes | 0.667 | [('FIN_0052_FY2011_10K', 3)] | [('FIN_0052_FY2011_10K', 3)] |
| Q_DEV_00053 | yes | 0.5 | [('FIN_0129_FY2008_10K', 4)] | [('FIN_0129_FY2008_10K', 4)] |
| Q_DEV_00120 | yes | 0.0 | [('FIN_0075_FY2009_10K', 4)] | [('FIN_0075_FY2009_10K', 4)] |
| Q_DEV_00139 | yes | 0.5 | [('FIN_0154_FY2017_10K', 7)] | [('FIN_0154_FY2017_10K', 7)] |
| Q_DEV_00150 | yes | 0.0 | [('FIN_0154_FY2012_10K', 4)] | [('FIN_0154_FY2012_10K', 4)] |
| Q_DEV_00268 | yes | 0.667 | [('FIN_0154_FY2017_10K', 7)] | [('FIN_0154_FY2017_10K', 7)] |
| Q_DEV_00315 | yes | 0.0 | [('FIN_0021_FY2016_10K', 9)] | [('FIN_0021_FY2016_10K', 9)] |
| Q_DEV_00341 | yes | 0.667 | [('FIN_0030_FY2015_10K', 2)] | [('FIN_0030_FY2015_10K', 2)] |
| Q_DEV_00008 | no | 0.0 | [('FIN_0112_FY2021_10K', 78), ('FIN_0112_FY2021_10K', 81)] | [('FIN_0112_FY2021_10K', 77)] |
| Q_DEV_00011 | no | 0.0 | [('FIN_0181_FY2021_10K', 82), ('FIN_0181_FY2024_10K', 84)] | [('FIN_0181_FY2024_10K', 43)] |
| Q_DEV_00016 | no | 0.0 | [('FIN_0096_FY2017_10K', 6)] | [('FIN_0096_FY2017_10K', 6)] |
| Q_DEV_00045 | no | 0.0 | [('FIN_0166_FY2006_10K', 6)] | [('FIN_0166_FY2006_10K', 4)] |
| Q_DEV_00067 | no | 0.0 | [('FIN_0096_FY2016_10K', 4)] | [('FIN_0096_FY2016_10K', 4)] |
| Q_DEV_00068 | no | 0.5 | [('FIN_0052_FY2016_10K', 4)] | [('FIN_0052_FY2016_10K', 4)] |
| Q_DEV_00080 | no | 0.0 | [('FIN_0154_FY2018_10K', 14)] | [('FIN_0154_FY2018_10K', 4)] |
| Q_DEV_00088 | no | 0.5 | [('FIN_0096_FY2003_10K', 5)] | [('FIN_0096_FY2003_10K', 5)] |
