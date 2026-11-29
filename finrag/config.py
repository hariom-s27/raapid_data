"""Configuration: one dataclass, one YAML file, named presets for the ablation ladder."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Config:
    # paths (relative to the repo root unless absolute)
    data_dir: str = 'data'
    artifacts_dir: str = 'artifacts'
    logs_dir: str = 'logs'
    # batch
    concurrency: int = 8
    build_workers: int = 0              # 0 = min(4, CPU count)
    # pipeline switches (the default is the final system; the ablation presets turn them off)
    routing: str = 'metadata'           # metadata | none (global BM25 over all pages, baseline only)
    tables: bool = True                 # row/column model and label x year lookup
    frames: bool = True                 # slot-based frames for questions that name a line item
    calculator: bool = True             # Python formulas; off = return the first operand
    overlay: bool = True                # amendment overlay
    overlay_scope: str = 'all'          # all | lookups_only
    abstain: bool = True                # evidence-based abstention; off = always answer
    injection_guard: bool = True        # skip rows from flagged lines; drop hostile question sentences
    freeform: bool = True               # rule-based solver for questions without a named line item
    box_trim: bool = True               # trim boxes to the digits
    # thresholds
    support_min_open: float = 0.0       # evidence gate for unprefixed, unquoted questions (set in config.yaml)
    support_min_prefixed: float = 0.0   # evidence gate for prefixed free-form questions (set in config.yaml)
    # failed-hypothesis switches
    fuzzy_labels: float = 0.0           # X1: token-overlap threshold for fuzzy line-item matching (0 = exact only)

    def hash(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:16]

    def with_overrides(self, **kw) -> 'Config':
        d = asdict(self)
        unknown = set(kw) - set(d)
        if unknown:
            raise KeyError(f'unknown config keys: {sorted(unknown)}')
        d.update(kw)
        return Config(**d)


def load_config(path='config.yaml', preset: str | None = None, root: str | None = None) -> Config:
    """read config.yaml; apply a named preset from its `presets:` section; resolve relative paths against `root`"""
    p = Path(path)
    raw = yaml.safe_load(p.read_text(encoding='utf-8')) if p.exists() else {}
    raw = raw or {}
    presets = raw.pop('presets', {}) or {}
    known = {f.name for f in fields(Config)}
    unknown = set(raw) - known
    if unknown:
        raise KeyError(f'{path}: unknown keys {sorted(unknown)}')
    cfg = Config(**raw)
    if preset and preset != 'final':
        if preset not in presets:
            raise KeyError(f'preset {preset!r} not in {path}; have {sorted(presets)}')
        cfg = cfg.with_overrides(**(presets[preset] or {}))
    base = Path(root) if root else p.resolve().parent
    return cfg.with_overrides(**{k: str((base / getattr(cfg, k)).resolve()) if not Path(getattr(cfg, k)).is_absolute() else getattr(cfg, k)
                                 for k in ('data_dir', 'artifacts_dir', 'logs_dir')})


def preset_names(path='config.yaml'):
    p = Path(path)
    raw = yaml.safe_load(p.read_text(encoding='utf-8')) if p.exists() else {}
    return ['final'] + sorted((raw or {}).get('presets', {}) or {})
