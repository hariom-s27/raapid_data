"""What was measured in a run: per-query latency, a summary, the machine. Nothing here is estimated or typed in."""
from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path


def percentile(values, p: float) -> float:
    """linear-interpolated percentile (the same definition as numpy's default)"""
    v = sorted(values)
    if not v:
        return 0.0
    k = (len(v) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def latency_summary(latencies_ms) -> dict:
    n = len(latencies_ms)
    return {'n': n,
            'mean_latency_s': round(sum(latencies_ms) / n / 1000.0, 6) if n else 0.0,
            'p50_latency_s': round(percentile(latencies_ms, 50) / 1000.0, 6),
            'p95_latency_s': round(percentile(latencies_ms, 95) / 1000.0, 6),
            'max_latency_s': round(max(latencies_ms) / 1000.0, 6) if n else 0.0}


def hardware() -> dict:
    ram_gb = None
    try:
        ram_gb = round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30, 1)
    except (ValueError, OSError, AttributeError):
        pass
    cpu = platform.processor() or platform.machine()
    try:
        with open('/proc/cpuinfo', encoding='utf-8') as f:
            for line in f:
                if line.lower().startswith('model name'):
                    cpu = line.split(':', 1)[1].strip()
                    break
    except OSError:
        pass
    return {'cpu': cpu, 'cpu_cores': os.cpu_count(), 'ram_gb': ram_gb, 'gpu': None,
            'os': platform.platform(), 'python': sys.version.split()[0]}


def write_run_log(path, record: dict):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = dict(record)
    record.setdefault('written_at', time.strftime('%Y-%m-%dT%H:%M:%S%z'))
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(record, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    tmp.replace(path)
