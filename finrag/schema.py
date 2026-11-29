"""The prediction contract (brief section 4.2), enforced by a model so a malformed row cannot be written."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator, model_validator

from . import ABSTAIN

_NUMBER = re.compile(r'^-?\d+(?:\.\d+)?$')


class Evidence(BaseModel):
    doc_id: str
    page: int = Field(ge=1)
    bbox: list[float]

    @field_validator('bbox')
    @classmethod
    def _box(cls, b):
        if len(b) != 4 or not (b[2] > b[0] and b[3] > b[1]):
            raise ValueError('bbox must be [x0, y0, x1, y1] with x1 > x0 and y1 > y0')
        return [float(v) for v in b]


class Prediction(BaseModel):
    query_id: str
    answer: str
    abstained: bool
    citations: list[str]
    evidence: list[Evidence]
    latency_ms: float = Field(ge=0)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0)

    @model_validator(mode='after')
    def _consistent(self):
        if self.abstained:
            if self.answer != ABSTAIN:
                raise ValueError('abstained rows must carry exactly INSUFFICIENT_EVIDENCE')
            if self.citations or self.evidence:
                raise ValueError('abstained rows carry no citations and no boxes')
        else:
            if not _NUMBER.match(self.answer):
                raise ValueError(f'answer must be one plain number, got {self.answer!r}')
            if not self.evidence:
                raise ValueError('an answered row needs at least one evidence box')
            if sorted(set(self.citations)) != sorted({e.doc_id for e in self.evidence}):
                raise ValueError('citations must be exactly the documents of the evidence boxes')
        return self
