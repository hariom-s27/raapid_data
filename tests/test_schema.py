"""The output contract of brief section 4.2."""
import pytest

from finrag import ABSTAIN
from finrag.schema import Prediction


def test_prediction_contract():
    ok = dict(query_id='Q1', answer='12.5', abstained=False, citations=['D1'],
              evidence=[{'doc_id': 'D1', 'page': 2, 'bbox': [1, 2, 3, 4]}], latency_ms=1.0, prompt_tokens=0,
              completion_tokens=0, estimated_cost_usd=0.0)
    Prediction(**ok)
    Prediction(**dict(ok, answer=ABSTAIN, abstained=True, citations=[], evidence=[]))
    for bad in (dict(ok, answer='12.5%'), dict(ok, answer='about 12'), dict(ok, evidence=[]),
                dict(ok, citations=['D2']), dict(ok, answer=ABSTAIN), dict(ok, abstained=True),
                dict(ok, evidence=[{'doc_id': 'D1', 'page': 0, 'bbox': [1, 2, 3, 4]}]),
                dict(ok, evidence=[{'doc_id': 'D1', 'page': 1, 'bbox': [3, 2, 1, 4]}])):
        with pytest.raises(Exception):
            Prediction(**bad)
