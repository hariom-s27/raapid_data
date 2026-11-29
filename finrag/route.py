"""Routing: which company does the question name, and which filings can hold the evidence.

Company names come only from corpus_index.jsonl. The same issuer can carry two names across filings ("Altria" and
"Altria Group, Inc."); the numeric block of the doc_id is the stable key. Aliases are the index names with legal
suffixes peeled off; the longest alias found in the question wins.
"""
from __future__ import annotations

import re

from .index import Index, company_key
from .textnorm import clean

_SUFFIX = re.compile(r',?\s*\b(incorporated|inc|corporation|corp|company|co|ltd|plc|limited)\b\.?\s*$', re.I)


def name_aliases(name: str):
    base = re.sub(r'\s*\((?:the|class [ab])\)', '', clean(name), flags=re.I).strip()
    out = [base]
    cur = re.sub(r'^the\s+', '', base, flags=re.I)
    out.append(cur)
    for _ in range(3):                              # peel legal suffixes one at a time from the right
        m = _SUFFIX.search(cur)
        if not m:
            break
        cur = cur[:m.start()].strip(' ,')
        out.append(cur)
    return [a for a in dict.fromkeys(out) if len(a) >= 3]


class Router:
    def __init__(self, index: Index):
        self.by_id = {d['doc_id']: d for d in index.corpus if d['doc_id'] in index.docs}
        self.docs = {}                               # company key -> [doc entries], oldest filing first
        alias = {}
        for d in sorted(self.by_id.values(), key=lambda d: (d['filing_date'], d['doc_id'])):
            key = company_key(d['doc_id'])
            self.docs.setdefault(key, []).append(d)
            for a in name_aliases(d['company']):
                alias.setdefault(a.lower(), set()).add(key)
        # an alias shared by two companies would be ambiguous; keep it only if it points to one
        self.alias = {a: sorted(k)[0] for a, k in alias.items() if len(k) == 1}
        self.ambiguous = sorted(a for a, k in alias.items() if len(k) > 1)
        pat = '|'.join(re.escape(a) for a in sorted(self.alias, key=lambda a: (-len(a), a)))
        self._re = re.compile(r'(?<![A-Za-z0-9])(' + pat + r')(?![A-Za-z0-9])', re.I) if pat else None

    def companies(self, text: str):
        """[(company key, matched text, start, end)] in order of appearance, longest alias at each position"""
        if self._re is None:
            return []
        out = []
        for m in self._re.finditer(clean(text)):
            out.append((self.alias[m.group(1).lower()], m.group(1), m.start(), m.end()))
        return out

    def company_keys(self, text: str):
        return list(dict.fromkeys(k for k, _, _, _ in self.companies(text)))

    def filing(self, company: str, fiscal_year: int, doc_type: str = '10-K'):
        for d in self.docs.get(company, []):
            if d['fiscal_year'] == fiscal_year and d['doc_type'] == doc_type:
                return d
        return None

    def filings(self, company: str, doc_type: str = '10-K'):
        """the company's filings of one type, latest filing first"""
        ds = [d for d in self.docs.get(company, []) if d['doc_type'] == doc_type]
        return sorted(ds, key=lambda d: (d['filing_date'], d['doc_id']), reverse=True)
