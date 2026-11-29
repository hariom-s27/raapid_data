"""finrag: grounded question answering over SEC filings.

Exact row lookup for questions that name a line item, Python arithmetic, a restatement overlay keyed by
(company, line item, fiscal year), evidence-based abstention, and one word box for every number used.
CPU only. No model is called anywhere in this package.
"""
__version__ = '1.0.0'
ABSTAIN = 'INSUFFICIENT_EVIDENCE'
