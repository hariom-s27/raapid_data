"""system_metrics.json from run logs; Windows CPU model and RAM are read locally at regeneration.

    python scripts/make_system_metrics.py --test-log logs/preds.run.json --test-preds preds.jsonl \
        --dev-preds dev_preds.jsonl --out system_metrics.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _evalkit import ROOT, SPLITS, load_gold, score  # noqa: E402

from finrag.telemetry import latency_summary  # noqa: E402


def windows_hardware(logged):
    """Enrich only a Windows laptop log's CPU model and total RAM; keep other fields unchanged."""
    hw = dict(logged)
    if sys.platform != 'win32' or not hw['os'].startswith('Windows'):
        return hw
    import ctypes
    from ctypes import wintypes
    import winreg

    class MemoryStatus(ctypes.Structure):
        _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD)] + [
            (name, ctypes.c_ulonglong) for name in (
                'ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile',
                'ullTotalVirtual', 'ullAvailVirtual', 'ullAvailExtendedVirtual')]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatus)]
    kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    hw['ram_gb'] = round(status.ullTotalPhys / 2 ** 30, 1)
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                        r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
        hw['cpu'] = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
    return hw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--test-log', required=True)
    ap.add_argument('--test-preds', required=True)
    ap.add_argument('--dev-preds', required=True)
    ap.add_argument('--dev-log')
    ap.add_argument('--out', default=str(ROOT / 'system_metrics.json'))
    a = ap.parse_args()
    log = json.loads(Path(a.test_log).read_text(encoding='utf-8'))
    preds = [json.loads(line) for line in open(a.test_preds, encoding='utf-8') if line.strip()]
    lat = latency_summary([p['latency_ms'] for p in preds])               # recomputed from the per-query telemetry
    assert log['batch']['n'] == len(preds), 'run log and predictions file disagree on the number of questions'
    assert abs(lat['mean_latency_s'] - log['latency']['mean_latency_s']) < 1e-6, 'run log and predictions disagree on latency'
    dev_preds = [json.loads(line) for line in open(a.dev_preds, encoding='utf-8') if line.strip()]
    m, _ = score(load_gold(SPLITS['dev']), dev_preds)
    hw = windows_hardware(log['hardware'])
    idx = json.loads((ROOT / 'artifacts' / 'index_meta.json').read_text(encoding='utf-8'))
    out = {
        'n_queries': len(preds),
        'concurrency': log['batch']['workers'],
        'mean_latency_s': lat['mean_latency_s'], 'p50_latency_s': lat['p50_latency_s'], 'p95_latency_s': lat['p95_latency_s'],
        'total_cost_usd': round(sum(p['estimated_cost_usd'] for p in preds), 6),
        'cost_method': 'Pure CPU inference, no model and no external API: $0 compute under section 4.3 of the brief. '
                       'No GPU-seconds and no tokens to price.',
        'total_prompt_tokens': sum(p['prompt_tokens'] for p in preds),
        'total_completion_tokens': sum(p['completion_tokens'] for p in preds),
        'hardware': f"CPU only: {hw['cpu']}, {hw['cpu_cores']} cores, {hw['ram_gb']} GB RAM, no GPU ({hw['os']})",
        'models_used': 'none (deterministic parsing, routing and arithmetic; no embedding model, no LLM)',
        'external_apis_used': False,
        'index_build_time_s': idx['index_build_time_s'],
        'peak_gpu_memory_gb': 0,
        'dev_scores': {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()
                       if k != 'by_subcategory' and not k.startswith(('n_freeform', 'acc_freeform', 'injection_abst', 'false_abst'))},
        'extra': {
            'batch_wall_s': log['batch']['batch_wall_s'], 'throughput_qps': log['batch']['throughput_qps'],
            'cpu_ms_mean_per_query': log['batch']['cpu_ms_mean'], 'max_latency_s': lat['max_latency_s'],
            'index_build_workers': idx['build_workers'], 'index_load_s': log['index_load_s'],
            'config_hash': log['config_hash'], 'index_sha256': idx['index_sha256'], 'python': hw['python'],
            'n_abstained': log['batch']['n_abstained'], 'n_errors': log['batch']['n_errors'],
            'latency_note': 'Per-query wall clock inside one process with 8 worker threads. Python runs one thread at a time, '
                            'so most of this figure is waiting for the interpreter lock; cpu_ms_mean_per_query is the work itself.',
            'dev_false_abstentions': m['false_abstentions'], 'dev_acc_freeform_all': round(m['acc_freeform_all'], 4),
        },
    }
    if a.dev_log:
        d = json.loads(Path(a.dev_log).read_text(encoding='utf-8'))
        out['extra']['dev_run'] = {'mean_latency_s': d['latency']['mean_latency_s'], 'p95_latency_s': d['latency']['p95_latency_s'],
                                   'batch_wall_s': d['batch']['batch_wall_s'], 'concurrency': d['batch']['workers']}
    metrics_path = Path(a.out)
    metrics_path.write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
