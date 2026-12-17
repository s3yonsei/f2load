#!/usr/bin/env python3
"""Compare the evaluator's F2Load runs with the baseline logs, claim by claim.

  fast27_ae/report.py [RESULTS_DIR]     (default fast27_ae/results)

Reads the runs of run_c1.sh to run_c4.sh from RESULTS_DIR and the baseline loads and
YCSB runs from fast27_ae/baseline_logs. Prints one section per claim with the paper's statement; a
claim whose runs are missing is skipped."""
import json, re, statistics, sys
from pathlib import Path

AE = Path(__file__).resolve().parent
BASE = AE / 'baseline_logs'
GB = 1e9


def manifest(d):
    return dict(l.split('=', 1) for l in (d / 'manifest.txt').read_text().splitlines() if '=' in l)


def rss_kb(time_txt):
    m = re.search(r'Maximum resident set size \(kbytes\): (\d+)', time_txt.read_text())
    return int(m.group(1)) if m else None


def done(d):
    return (d / 'driver.log').exists() and 'LOAD_DONE rc=0' in (d / 'driver.log').read_text()


def runs(root, prefix):
    return sorted((d for d in root.glob(prefix + '_r*') if done(d)), key=lambda d: int(d.name.rsplit('_r', 1)[1]))


def ycsb(root, run):
    """{workload: result} of the YCSB runs whose run-id matches RUN (a glob)."""
    out = {}
    for f in root.glob(run + '/**/result.json'):
        r = json.loads(f.read_text())
        out.setdefault(r['workload'], []).append(r)
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def pct(a, b):
    return 100 * (a - b) / b


def row(name, base, f2, note=''):
    print(f'  {name:34}{base:>16}{f2:>16}  {note}')


def head(title, paper):
    print(f'\n== {title}\n   paper: {paper}')
    row('', 'baseline', 'F2Load')


def main():
    res = Path(sys.argv[1]) if len(sys.argv) > 1 else AE / 'results'
    print(f'results: {res}\nbaseline logs: {BASE}')

    # C1: loading time at each size
    sizes = [n for n in (1, 2, 4) if runs(res, f'f2_{n}t')]
    if sizes:
        head('C1. Loading speed (1 KB pairs)',
             'F2Load loads far faster than the baseline: 16.6-47.9x for 1 KB pairs from 500 GB to 8 TB.')
        for n in sizes:
            tb = mean(float(manifest(d)['elapsed_sec']) for d in sorted(BASE.glob(f'load_{n}t_r*')))
            tf = mean(float(manifest(d)['phase1_elapsed_sec']) for d in runs(res, f'f2_{n}t'))
            row(f'loading time at {n} TB (s)', f'{tb:.0f}', f'{tf:.0f}', f'speedup {tb / tf:.1f}x')

    # C2: YCSB on the 1 TB DBs
    yb, yf = ycsb(BASE, 'ycsb_1t_r*'), ycsb(res, 'ycsb_c2_1t_r*')
    if yf:
        head('C2. Fidelity (YCSB on 1 TB)',
             'YCSB throughput differs by under 1% except YCSB C (up to 8%); filter checks by under 3%; '
             'positive lookups by 0.1 pp or less on A, B, D and F.')
        for w in sorted(set(yb) & set(yf)):
            ob, of = mean(r['ops_per_sec'] for r in yb[w]), mean(r['ops_per_sec'] for r in yf[w])
            row(f'{w} throughput (ops/s, n={len(yb[w])}/{len(yf[w])})', f'{ob:,.0f}', f'{of:,.0f}', f'{pct(of, ob):+.1f}%')
            fb, ff = mean(r['filter_probes_per_read'] for r in yb[w]), mean(r['filter_probes_per_read'] for r in yf[w])
            if fb and ff:
                row(f'{w} filter checks per read', f'{fb:.3f}', f'{ff:.3f}', f'{pct(ff, fb):+.1f}%')
            pb, pf = mean(r['positive_lookup_pct'] for r in yb[w]), mean(r['positive_lookup_pct'] for r in yf[w])
            if pb is not None and pf is not None:
                row(f'{w} positive lookups (%)', f'{pb:.2f}', f'{pf:.2f}', f'{pf - pb:+.2f} pp')

    # C3: exact key preservation
    ex = runs(res, 'exact_1t')
    if ex:
        head('C3. Exact key preservation (1 TB)',
             'recovers 99.61% of the ingested keys on average, never generates a key that was not ingested, '
             'and keeps YCSB C positive lookups within 0.3 pp of the baseline.')
        ks = [dict(l.split('=') for l in (d / 'keyset.txt').read_text().split()) for d in ex if (d / 'keyset.txt').exists()]
        if ks:
            row('ingested keys recovered (%)', '100.00', f'{mean(float(k["recovered_pct"]) for k in ks):.2f}',
                'min %.2f%%' % min(float(k['recovered_pct']) for k in ks))
            row('keys never ingested', '0', f'{max(int(k["extra"]) for k in ks)}', 'max over runs')
        ye = ycsb(res, 'ycsb_exact_1t_r*')
        if 'workloadc' in yb and 'workloadc' in ye:
            pb, pe = mean(r['positive_lookup_pct'] for r in yb['workloadc']), mean(r['positive_lookup_pct'] for r in ye['workloadc'])
            row('workloadc positive lookups (%)', f'{pb:.2f}', f'{pe:.2f}', f'{pe - pb:+.2f} pp')

    # C4: memory overhead
    mem = runs(res, 'mem_1t')
    if mem:
        head('C4. Memory overhead (1 TB)', "F2Load's peak RSS is 0.12% of the dataset size with 1 KB pairs "
             "and 0.47% with 100 B pairs.")
        cmd = (mem[0] / 'phase1' / 'command.sh').read_text()
        size = int(re.search(r'--num=(\d+)', cmd).group(1)) * sum(
            int(re.search(r'--%s=(\d+)' % k, cmd).group(1)) for k in ('key_size', 'value_size'))
        rf = max(rss_kb(d / 'phase1' / 'time.txt') for d in mem) * 1024
        rb = max(rss_kb(d / 'time.txt') for d in sorted(BASE.glob('load_1t_r*'))) * 1024
        row('peak RSS (GB)', f'{rb / GB:.2f}', f'{rf / GB:.2f}', f'F2Load = {100 * rf / size:.2f}% of the dataset')
    return 0


if __name__ == '__main__':
    sys.exit(main())
