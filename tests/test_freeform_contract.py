"""The proposer/executor split: anything that returns "operation + operand cells" can replace the rule proposer.
A mock proposer drives the real executor, overlay, boxes and output contract."""
from finrag.compute import Operand
from finrag.freeform import Program, execute
from finrag.pipeline import Pipeline


class MockProposer:
    """stands in for a model: picks two cells of the index by label and year"""
    def __init__(self, index):
        self.index = index

    def propose_stated(self, q, use_inj=False):
        return None

    def propose(self, q, use_inj=False):
        di = self.index.docs['FIN_9001_FY2021_10K']
        row = next(r for r in di.rows if r.label == 'Net income')
        cells = {c.year: c for c in row.cells}
        ops = [Operand(cells[y].value, di.doc_id, row.page, cells[y].bbox, cells[y].text, row.label, y, False, None, 'cell')
               for y in (2021, 2020)]
        return Program('pct_change', ops, score=1.0, support=1.0, note='mock proposer')


def test_executor_accepts_any_proposer(tiny):
    pipe = Pipeline(tiny['index'], tiny['cfg'], proposer=MockProposer(tiny['index']))
    out, trace = pipe.answer('Acme Robotics, annual report (Form 10-K) for fiscal year 2021: how did profit move?')
    # the 2020 operand is replaced by the restated value (140), so the answer is (210-140)/140 and two filings are cited
    assert out['answer'] == '50'
    assert sorted(out['citations']) == ['FIN_9001_FY2020_10KA', 'FIN_9001_FY2021_10K']
    assert trace['notes'] == ['mock proposer'] and len(out['evidence']) == 2


def test_execute_conventions():
    def op(v):
        return Operand(v, 'D', 1, (0, 0, 1, 1), str(v), 'x', None, False, None, 'cell')
    assert execute(Program('pct_change', [op(150), op(120)])) == 25.0
    assert execute(Program('pct_change', [op(-50), op(-100)])) == -50.0      # two losses: magnitudes compared
    assert execute(Program('pct_of', [op(-30), op(120)])) == 25.0
    assert execute(Program('ratio', [op(3), op(4)])) == 0.75
    assert execute(Program('diff', [op(3), op(4)])) == -1
    assert execute(Program('sum', [op(3), op(4), op(5)])) == 12
    assert execute(Program('avg', [op(3), op(5)])) == 4
