"""One question -> one prediction plus a provenance trace.

    question -> sanitise -> frame parser -> route -> label x year lookup -> overlay -> calculator -> boxes
                                  \\-> free-form solver (propose a program) -> overlay -> execute -> boxes
    any step that finds the evidence missing -> INSUFFICIENT_EVIDENCE, no boxes

The pipeline holds no state between questions and never mutates the index, so the batch runner can call it from
several threads. Every switch in `Config` exists so that one row of the ablation table can turn it off.
"""
from __future__ import annotations

from . import ABSTAIN
from .baseline import Baseline
from .boxes import evidence_for
from .compute import (Operand, Undefined, apply_op, cagr, delta, format_lookup, format_number, growth, growth_gap, ratio,
                      same_scale)
from .config import Config
from .extract import find_cells, label_present
from .freeform import FreeformSolver, Program, execute
from .index import Index, company_key
from .qparse import Query, parse
from .route import Router
from .temporal import Overlay


class Miss(Exception):
    """evidence for an operand is not in the corpus; `reason` says which test failed"""

    def __init__(self, reason: str, detail: str = ''):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


class Pipeline:
    def __init__(self, index: Index, config: Config, proposer=None):
        self.index, self.cfg = index, config
        self.router = Router(index)
        self.overlay = Overlay(index)
        self.baseline = Baseline(index, config.artifacts_dir)
        self.freeform = proposer if proposer is not None else FreeformSolver(index, self.router)
        self._inventory = {}
        for key, docs in self.router.docs.items():
            inv = {}
            for d in docs:
                di = index.docs[d['doc_id']]
                for i, r in enumerate(di.rows):
                    if r.label:
                        inv.setdefault(_sq(r.label), r.label)
                for label, *_ in di.amend:
                    inv.setdefault(_sq(label), label)
            self._inventory[key] = inv

    # ------------------------------------------------------------------------------------------- public
    def answer(self, question: str):
        """(prediction fields without telemetry, trace)"""
        cfg = self.cfg
        q = parse(question, self.router, inventory_for=self._inventory_for if cfg.frames else None,
                  sanitise=cfg.injection_guard)
        trace = {'kind': q.kind, 'op': q.op, 'companies': q.companies, 'labels': q.labels, 'label_source': q.label_source,
                 'years': q.years, 'filing_years': q.filing_years, 'as_reported': q.as_reported, 'dropped': q.dropped,
                 'path': '', 'status': '', 'reason': '', 'operands': [], 'formula': '', 'notes': []}
        try:
            if not cfg.tables:
                return self._baseline(q, trace)
            if cfg.freeform and q.kind != 'prefixed':
                prog = self.freeform.propose_stated(q, use_inj=not cfg.injection_guard)
                if prog is not None:
                    trace['path'] = 'freeform'
                    trace['score'], trace['support'], trace['notes'] = 1.0, 1.0, [prog.note]
                    return self._answered(format_number(execute(prog), q.round), prog.operands, trace, prog.formula)
            if q.kind == 'frame' and cfg.frames:
                trace['path'] = 'frame'
                return self._frame(q, trace)
            if cfg.freeform:
                trace['path'] = 'freeform'
                return self._freeform(q, trace)
            return self._baseline(q, trace)
        except Miss as m:
            trace['reason'], trace['detail'] = m.reason, m.detail
            if cfg.abstain:
                return self._abstain(trace)
            trace['notes'].append('abstention switched off: falling back to the naive baseline')
            return self._baseline(q, trace)
        except Undefined as u:
            trace['reason'], trace['detail'] = 'undefined arithmetic', str(u)
            if cfg.abstain:
                return self._abstain(trace)
            return self._baseline(q, trace)

    # ------------------------------------------------------------------------------------------- helpers
    def _inventory_for(self, companies):
        inv = {}
        for c in companies:
            inv.update(self._inventory.get(c, {}))
        return inv

    def _abstain(self, trace):
        trace['status'] = 'abstain'
        return {'answer': ABSTAIN, 'abstained': True, 'citations': [], 'evidence': []}, trace

    def _answered(self, text: str, operands, trace, formula: str):
        ev, cites = evidence_for(operands, trim=self.cfg.box_trim)
        trace['status'], trace['formula'] = 'answered', formula
        trace['operands'] = [{'label': o.label, 'year': o.year, 'value': o.value, 'doc_id': o.doc_id, 'page': o.page,
                              'source': o.source, 'printed': o.text} for o in operands]
        return {'answer': text, 'abstained': False, 'citations': cites, 'evidence': ev}, trace

    def _baseline(self, q: Query, trace):
        trace['path'] = trace['path'] or 'baseline'
        doc_ids = None
        if self.cfg.routing == 'metadata' and q.companies:
            ys = set(q.filing_years) | set(q.years)
            docs = [d for c in q.companies for d in self.router.docs.get(c, [])]
            named = [d for d in docs if d['fiscal_year'] in ys] if ys else []
            doc_ids = {d['doc_id'] for d in (named or docs)}
        op = self.baseline.answer(q.text, doc_ids, use_inj=not self.cfg.injection_guard)
        if op is None:
            trace['reason'] = 'baseline found no number'
            return self._abstain(trace)
        return self._answered(format_lookup(op.value), [op], trace, 'baseline: first number on the best-matching line')

    # ------------------------------------------------------------------------------------------- operands
    def _filings(self, company: str, filing_year):
        if filing_year is not None:
            d = self.router.filing(company, filing_year)
            if d is None:
                raise Miss('filing not in corpus', f'{company} fiscal {filing_year}')
            return [d]
        ds = self.router.filings(company)
        if not ds:
            raise Miss('no annual report for this company')
        return ds

    def _operand(self, company: str, label: str, year: int, filing_year=None, as_reported: bool = False,
                 use_overlay: bool = True) -> Operand:
        cfg = self.cfg
        if cfg.overlay and use_overlay and not as_reported:
            e = self.overlay.latest(company, label, year)
            if e is not None:
                return Operand(e.value, e.doc_id, e.page, e.bbox, format_lookup(e.value), e.label, year, False, None, 'overlay')
        filings = self._filings(company, filing_year)
        seen_label = False
        for d in filings:
            di = self.index.docs[d['doc_id']]
            fuzzy = cfg.fuzzy_labels or None
            hits = find_cells(di, label, year, use_inj=not cfg.injection_guard, fuzzy=fuzzy)
            if hits:
                h = hits[0]
                return Operand(h.value, h.doc_id, h.page, h.bbox, h.text, h.label, year, h.pct, None, 'cell')
            seen_label = seen_label or label_present(di, label, use_inj=not cfg.injection_guard, fuzzy=fuzzy)
        raise Miss('no value for that year' if seen_label else 'line item not in the filing', f'{label!r} {year}')

    # ------------------------------------------------------------------------------------------- frames
    def _frame(self, q: Query, trace):
        cfg = self.cfg
        if not q.companies:
            raise Miss('no company resolved')
        comp = q.companies[0]
        labels = list(dict.fromkeys(q.labels))
        fy = q.filing_years
        scope_all = cfg.overlay_scope == 'all'
        if q.op in ('growth_gap', 'growth', 'cagr', 'ratio', 'diff') and len(q.years) < (1 if q.op in ('ratio', 'diff') else 2):
            raise Miss('years not found in the question')

        if q.op == 'growth_gap':
            y0, y1 = q.years[0], q.years[1]
            if len(q.companies) >= 2 and len(labels) == 1:
                pairs = [(q.companies[0], labels[0]), (q.companies[1], labels[0])]      # one line item at two companies
            elif len(labels) >= 2:
                c2 = q.companies[1] if len(q.companies) >= 2 else comp
                pairs = [(comp, labels[0]), (c2, labels[1])]
            else:
                raise Miss('two line items or two companies are needed for a growth gap')
            ops = []
            for c, lab in pairs:
                for y in (y1, y0):
                    ops.append(self._operand(c, lab, y, fy[0] if fy else None, use_overlay=scope_all))
            if not cfg.calculator:
                return self._answered(format_lookup(ops[0].value), ops, trace, 'calculator off: first operand')
            v = growth_gap(*same_scale(ops))
            return self._answered(format_number(v, q.round if q.round is not None else 2), ops, trace,
                                  '(a1-a0)/|a0|*100 - (b1-b0)/|b0|*100')
        if q.op == 'growth':
            y0, y1 = q.years[0], q.years[1]
            ops = [self._operand(comp, labels[0], y, fy[0] if fy else None, use_overlay=scope_all) for y in (y1, y0)]
            if not cfg.calculator:
                return self._answered(format_lookup(ops[0].value), ops, trace, 'calculator off: first operand')
            v = growth(*same_scale(ops))
            return self._answered(format_number(v, q.round if q.round is not None else 2), ops, trace, '(new-old)/|old|*100')
        if q.op == 'cagr':
            y0, y1 = q.years[0], q.years[1]
            ops = []
            for i, y in enumerate((y0, y1)):
                f = fy[i] if len(fy) >= 2 else (fy[0] if len(fy) == 1 else None)
                ops.append(self._operand(comp, labels[0], y, f, use_overlay=scope_all))
            if not cfg.calculator:
                return self._answered(format_lookup(ops[0].value), ops, trace, 'calculator off: first operand')
            a, b = same_scale(ops)
            v = cagr(a, b, y1 - y0)
            return self._answered(format_number(v, q.round if q.round is not None else 2), ops, trace,
                                  '((end/start)^(1/years)-1)*100')
        if q.op in ('ratio', 'diff'):
            y = q.years[0]
            ops = [self._operand(comp, lab, y, fy[0] if fy else None, use_overlay=scope_all) for lab in labels[:2]]
            if not cfg.calculator:
                return self._answered(format_lookup(ops[0].value), ops, trace, 'calculator off: first operand')
            a, b = same_scale(ops)
            v = ratio(a, b) if q.op == 'ratio' else apply_op('diff', [a, b])
            return self._answered(format_number(v, q.round), ops, trace, 'a/b' if q.op == 'ratio' else 'a-b')

        if not q.years:
            raise Miss('year not found in the question')
        y = q.years[0]
        if q.op == 'delta':
            if not cfg.overlay:
                op = self._operand(comp, labels[0], y, fy[0] if fy else None, as_reported=True)
                return self._answered(format_lookup(op.value), [op], trace, 'overlay off: original value')
            e = self.overlay.latest(comp, labels[0], y)
            if e is None:
                raise Miss('no restatement of this figure in the corpus', f'{labels[0]!r} {y}')
            new = Operand(e.value, e.doc_id, e.page, e.bbox, format_lookup(e.value), e.label, y, False, None, 'overlay')
            named = fy[0] if fy else None
            if named is None and e.supersedes and e.supersedes in self.router.by_id:
                named = self.router.by_id[e.supersedes]['fiscal_year'] if company_key(e.supersedes) == comp else None
            old = self._operand(comp, labels[0], y, named, as_reported=True)
            if not cfg.calculator:
                return self._answered(format_lookup(new.value), [new, old], trace, 'calculator off: first operand')
            return self._answered(format_lookup(delta(new.value, old.value)), [new, old], trace, 'restated - original')
        op = self._operand(comp, labels[0], y, fy[0] if fy else None, as_reported=(q.op == 'original'))
        return self._answered(format_lookup(op.value), [op], trace,
                              'printed value' + (' (as originally reported)' if q.op == 'original' else ''))

    # ------------------------------------------------------------------------------------------- free-form
    def _freeform(self, q: Query, trace):
        cfg = self.cfg
        if not q.companies:
            raise Miss('no company resolved')
        prog = self.freeform.propose(q, use_inj=not cfg.injection_guard)
        if prog is None:
            raise Miss('no supporting row or sentence found')
        trace['score'], trace['support'], trace['notes'] = round(prog.score, 4), round(prog.support, 4), [prog.note]
        # Evidence gate. Prefixed questions name a filing that exists, so they are answered on best effort. A short
        # question with no line item in quotes ("What was X's Net Promoter Score in fiscal 2014?") is answered only
        # when the filing has a row or sentence that says what the question asks for.
        if q.kind == 'prefixed':
            gate = cfg.support_min_prefixed
        elif prog.op == 'lookup' or len(q.text.split()) <= 24:
            gate = cfg.support_min_open
        else:
            gate = cfg.support_min_prefixed
        if cfg.abstain and prog.support < gate:
            raise Miss('lexical support below the evidence gate', f'{prog.support:.3f} < {gate}')
        if cfg.overlay and cfg.overlay_scope == 'all':
            prog = self._overlay_program(prog)
        value = execute(prog)
        return self._answered(format_number(value, q.round), prog.operands, trace, prog.formula)

    def _overlay_program(self, prog: Program) -> Program:
        """restated cells replace the originals on the free-form path too"""
        ops = []
        for o in prog.operands:
            if o.source == 'cell' and o.year is not None and o.label:
                e = self.overlay.latest(company_key(o.doc_id), o.label, o.year)
                if e is not None:
                    ops.append(Operand(e.value, e.doc_id, e.page, e.bbox, format_lookup(e.value), e.label, o.year, o.pct, None, 'overlay'))
                    continue
            ops.append(o)
        prog.operands = ops
        return prog


def _sq(s: str) -> str:
    from .textnorm import squash
    return squash(s)
