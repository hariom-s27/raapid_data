"""End-to-end behaviour on the synthetic corpus in conftest.py: calculation paths, paraphrases, failure policy."""
import pytest

from finrag import ABSTAIN
from finrag.batch import run_batch
from finrag.index import build_index, load_index
from finrag.pipeline import Pipeline

A = "Acme Robotics"


def ask(tiny, q, **over):
    pipe = tiny['pipe'] if not over else Pipeline(tiny['index'], tiny['cfg'].with_overrides(**over))
    return pipe.answer(q)[0]


def test_cagr_across_two_filings(tiny):
    out = ask(tiny, f'Taking "Total revenue" for 2019 from {A}\'s annual report (Form 10-K) for fiscal year 2020 and for '
                    '2021 from its annual report for fiscal year 2021, what was the compound annual growth rate (CAGR) of '
                    '"Total revenue" between 2019 and 2021? Express it as a percentage rounded to two decimal places.')
    assert out['answer'] == '22.47' and len(out['citations']) == 2


def test_freeform_percentage_change(tiny):
    out = ask(tiny, f'{A}, annual report (Form 10-K) for fiscal year 2021: What was the percentage change in total revenue '
                    'from 2020 to 2021?')
    assert out['answer'] == '25' and len(out['evidence']) == 2


@pytest.mark.parametrize('q', [
    f'What was {A}\'s "Total revenue" for FY2021?',
    f'What was {A}\'s “Total revenue” for fiscal year 2021?',
    f'What was {A}\'s Total revenue for fiscal year 2021?',
    f'For fiscal year 2021, what was {A}\'s "Total revenue"?',
])
def test_paraphrases_give_the_same_answer(tiny, q):
    assert ask(tiny, q)['answer'] == '1500'


def test_a_crashing_question_becomes_an_abstention(tiny):
    class Broken:
        def answer(self, question):
            if 'boom' in question:
                raise RuntimeError('simulated failure')
            return tiny['pipe'].answer(question)
    qs = [('Q1', 'boom'), ('Q2', f'What was {A}\'s "Total revenue" for fiscal year 2021?')]
    rows, traces, stats, errors = run_batch(Broken(), qs, workers=2)
    assert rows[0]['answer'] == ABSTAIN and rows[0]['abstained'] and rows[0]['evidence'] == []
    assert rows[1]['answer'] == '1500' and stats['n_errors'] == 1 and errors[0]['query_id'] == 'Q1'


def test_a_malformed_prediction_becomes_an_abstention(tiny):
    class Sloppy:
        def answer(self, question):
            return {'answer': 'about 12%', 'abstained': False, 'citations': [], 'evidence': []}, {}
    rows, _, stats, _ = run_batch(Sloppy(), [('Q1', 'anything')], workers=1)
    assert rows[0]['answer'] == ABSTAIN and stats['n_errors'] == 1


def test_missing_pdf_is_skipped_not_fatal(tiny, tmp_path):
    import shutil
    data = tmp_path / 'data'
    shutil.copytree(tiny['data'], data)
    (data / 'corpus' / 'FIN_9002_FY2020_10K.pdf').unlink()
    (data / 'corpus' / 'FIN_9001_FY2021_10K.pdf').write_bytes(b'not a pdf')
    meta = build_index(data, tmp_path / 'art', workers=1, log=lambda *_: None)
    assert meta['n_docs'] == 2 and len(meta['skipped_files']) == 2
    pipe = Pipeline(load_index(tmp_path / 'art'), tiny['cfg'])
    assert pipe.answer(f'What was {A}\'s "Total revenue" for fiscal year 2020?')[0]['answer'] == '1200'
    assert pipe.answer('What was Borealis Foods\'s "Total revenue" for fiscal year 2020?')[0]['abstained']


def test_baseline_rows_answer_with_a_number_and_a_box(tiny):
    """ablation rows B0 and B1 (BM25 page search, first number on the best line) must run, not only exist"""
    q = f'What was {A}\'s "Total revenue" for fiscal year 2021?'
    b0 = ask(tiny, q, routing='none', tables=False, frames=False, calculator=False, overlay=False, abstain=False,
             injection_guard=False, freeform=False, box_trim=False)
    b1 = ask(tiny, q, routing='metadata', tables=False, frames=False, calculator=False, overlay=False, abstain=False,
             injection_guard=False, freeform=False, box_trim=False)
    for out in (b0, b1):
        assert not out['abstained'] and float(out['answer']) == float(out['answer']) and len(out['evidence']) == 1
    assert b1['citations'][0].startswith('FIN_9001')            # routing keeps the search inside the company's filings


def test_rows_labelled_by_year(tiny):
    out = ask(tiny, 'Borealis Foods, annual report (Form 10-K) for fiscal year 2020: What was the ratio of the 2021 lease '
                    'payments to 2023?')
    assert out['answer'] == '0.3333' and len(out['evidence']) == 2


def test_year_missing_from_a_schedule_is_not_an_internal_error(tiny):
    """audit finding 9: a year named in the question but absent from the schedule raised KeyError"""
    qs = [('Q1', 'Borealis Foods, annual report (Form 10-K) for fiscal year 2020: what is the ratio of 2022 to 2021 and '
                 '2023 payments?')]
    rows, _, stats, errors = run_batch(tiny['pipe'], qs, workers=1)
    assert errors == [] and stats['n_errors'] == 0


def test_question_reader_accepts_bom_and_reports_bad_lines(tmp_path):
    from finrag.qio import read_questions
    good = tmp_path / 'bom.jsonl'
    good.write_bytes(b'\xef\xbb\xbf' + b'{"query_id": "Q1", "question": "What?"}\r\n\r\n{"query_id": "Q2", "question": "Why?"}\n')
    assert read_questions(good) == [('Q1', 'What?'), ('Q2', 'Why?')]
    bad = tmp_path / 'bad.jsonl'
    bad.write_text('{"query_id": "Q1", "question": "What?"}\n{not json}\n', encoding='utf-8')
    with pytest.raises(ValueError, match='line 2'):
        read_questions(bad)
    dup = tmp_path / 'dup.jsonl'
    dup.write_text('{"query_id": "Q1", "question": "a"}\n{"query_id": "Q1", "question": "b"}\n', encoding='utf-8')
    with pytest.raises(ValueError, match='duplicate query_id'):
        read_questions(dup)


def test_missing_corpus_fails_loudly(tiny, tmp_path):
    """audit finding 1: an index with no documents used to be written and every question abstained with exit code 0"""
    import shutil
    from finrag.index import IndexBuildError
    data = tmp_path / 'data'
    data.mkdir()
    shutil.copy(tiny['data'] / 'corpus_index.jsonl', data / 'corpus_index.jsonl')
    with pytest.raises(IndexBuildError):
        build_index(data, tmp_path / 'art', workers=1, log=lambda *_: None)
    assert not (tmp_path / 'art' / 'index.pkl').exists()


def test_index_is_stale_when_the_corpus_or_the_page_store_changes(tiny, tmp_path):
    import shutil
    from finrag.index import index_status
    data, art = tmp_path / 'data', tmp_path / 'art'
    shutil.copytree(tiny['data'], data)
    victim = data / 'corpus' / 'FIN_9002_FY2020_10K.pdf'
    keep = victim.read_bytes()
    victim.unlink()
    build_index(data, art, workers=1, log=lambda *_: None)          # one file missing: built, with the file listed as skipped
    assert index_status(data, art) == 'ok'
    victim.write_bytes(keep)                                         # the PDF appears later
    assert index_status(data, art) != 'ok'
    build_index(data, art, workers=1, log=lambda *_: None)
    assert index_status(data, art) == 'ok'
    (art / 'pages.pkl').unlink()
    assert index_status(data, art) != 'ok'
