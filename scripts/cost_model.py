#!/usr/bin/env python3
"""Cost model by the brief's rules (section 4.3). Every input is visible on the command line.

    python scripts/cost_model.py                       # the measured system: CPU only, no API
    python scripts/cost_model.py --gpu-seconds 1680    # what a GPU fallback would cost
    python scripts/cost_model.py --prompt-tokens 2520000 --completion-tokens 84000 \
           --usd-per-m-input 0.10 --usd-per-m-output 0.50

Rules, quoted from the brief: API tokens at list price; local GPU time at $0.00015 per GPU-second (T4-equivalent);
pure CPU inference may be reported as $0 compute.

One row checked by hand: 840 questions x 3,000 input tokens = 2,520,000 tokens -> 2.52 x $0.10 = $0.252;
840 x 100 output tokens = 84,000 -> 0.084 x $0.50 = $0.042; total $0.294.
"""
import argparse
import json

GPU_USD_PER_SECOND = 0.00015


def cost(gpu_seconds=0.0, prompt_tokens=0, completion_tokens=0, usd_per_m_input=0.0, usd_per_m_output=0.0):
    gpu = gpu_seconds * GPU_USD_PER_SECOND
    api = prompt_tokens / 1e6 * usd_per_m_input + completion_tokens / 1e6 * usd_per_m_output
    return {'gpu_usd': round(gpu, 6), 'api_usd': round(api, 6), 'cpu_usd': 0.0, 'total_usd': round(gpu + api, 6)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--gpu-seconds', type=float, default=0.0)
    ap.add_argument('--prompt-tokens', type=int, default=0)
    ap.add_argument('--completion-tokens', type=int, default=0)
    ap.add_argument('--usd-per-m-input', type=float, default=0.0)
    ap.add_argument('--usd-per-m-output', type=float, default=0.0)
    a = ap.parse_args()
    out = cost(a.gpu_seconds, a.prompt_tokens, a.completion_tokens, a.usd_per_m_input, a.usd_per_m_output)
    out['inputs'] = vars(a)
    out['method'] = ('API tokens x list price + GPU-seconds x $0.00015; pure CPU inference reported as $0 compute '
                     '(brief section 4.3)')
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
