#!/usr/bin/env python3
"""Compare the evaluator's F2Load runs with the baseline logs, claim by claim.

  fast27_ae/report.py [RESULTS_DIR]     (default fast27_ae/results)

Reads the runs of run_c1_c3.sh, run_c4.sh and run_scale.sh from RESULTS_DIR and the baseline loads and
YCSB runs from fast27_ae/baseline_logs. Prints one section per claim with the paper's statement; a
claim whose runs are missing is skipped."""
import json, re, statistics, sys
from pathlib import Path

AE = Path(__file__).resolve().parent
BASE = AE / 'baseline_logs'
GB = 1e9


def manifest(d):
    return dict(l.split('=', 1) for l in (d / 'manifest.txt').read_text().splitlines() if '=' in l)


def levels(log):
    """{level: (files, MB)} from the last levelstats table of a db_bench log."""
    t = re.findall(r'Level Files Size\(MB\)\n-+\n((?:\s*\d+\s+\d+\s+\d+\n)+)', log.read_text(errors='replace'))
    return {int(l): (int(f), int(mb)) for l, f, mb in re.findall(r'(\d+)\s+(\d+)\s+(\d+)', t[-1])} if t else {}


def rss_kb(time_txt):
    m = re.search(r'Maximum resident set size \(kbytes\): (\d+)', time_txt.read_text())
    return int(m.group(1)) if m else None


def rocksdb_writes(log):
    """Flush + compaction bytes from the last stats dump of a db_bench log."""
    text = log.read_text(errors='replace')
    flush = re.findall(r'Flush\(GB\): cumulative ([\d.]+)', text)
    comp = re.findall(r'Cumulative compaction: ([\d.]+) GB write', text)
    return (float(flush[-1]) + float(comp[-1])) * GB if flush and comp else None


def f2_writes(d, m):
    """Device writes of an F2Load load: sysmon over both phases, else the size of the final DB."""
    w = [d / p / 'sysmon.json' for p in ('phase1', 'phase2')]
    if all(f.exists() for f in w):
        return sum(json.loads(f.read_text())['disk_write_bytes'] for f in w)
    return float(m['db_bytes_final'])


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
    f2 = runs(res, 'f2_1t')
    base = [d for d in sorted(BASE.glob('load_1t_r*'))]
    print(f'results: {res}\nbaseline logs: {len(base)} loads of 1 TB; F2Load runs found: {len(f2)} (1 TB)')

    # C1: loading time and device writes
    if f2:
        head('C1. Loading speed (1 TB, 1 KB pairs)',
             'F2Load loads far faster than the baseline (16.6-47.9x for 1 KB pairs) and cuts disk writes by about 95-97%.')
        tb = mean(float(manifest(d)['elapsed_sec']) for d in base)
        tf = mean(float(manifest(d)['phase1_elapsed_sec']) for d in f2)
        row('loading time, mean (s)', f'{tb:.0f}', f'{tf:.0f}', f'speedup {tb / tf:.1f}x')
        wb = mean(rocksdb_writes(d / 'stdout_stderr.log') for d in base)
        wf = mean(f2_writes(d, manifest(d)) for d in f2)
        row('writes to the device, mean (GB)', f'{wb / GB:.0f}', f'{wf / GB:.0f}', f'reduction {100 * (1 - wf / wb):.1f}%')
        for size in (2, 4):
            sb, sf = sorted(BASE.glob(f'load_{size}t_r*')), runs(res, f'f2_{size}t')
            if sb and sf:
                tb2 = mean(float(manifest(d)['elapsed_sec']) for d in sb)
                tf2 = mean(float(manifest(d)['phase1_elapsed_sec']) for d in sf)
                row(f'loading time at {size} TB (s)', f'{tb2:.0f}', f'{tf2:.0f}', f'speedup {tb2 / tf2:.1f}x')

    # C2: tree shape and YCSB
    if f2:
        head('C2. Fidelity (1 TB)',
             'level sizes differ by about 1% or less and SST counts by under 2%; YCSB throughput, filter checks '
             'and positive lookups match the baseline (YCSB C throughput varies by up to 8%).')
        lb = [levels(d / 'stdout_stderr.log') for d in base]
        lf = [levels(d / 'phase2' / 'stdout_stderr.log') for d in f2]
        for l in sorted({l for x in lb + lf for l in x if x[l][0]}):
            fb, ff = mean(x.get(l, (0, 0))[0] for x in lb), mean(x.get(l, (0, 0))[0] for x in lf)
            sb, sf = mean(x.get(l, (0, 0))[1] for x in lb), mean(x.get(l, (0, 0))[1] for x in lf)
            row(f'L{l} SSTs / size (MB)', f'{fb:.0f} / {sb:.0f}', f'{ff:.0f} / {sf:.0f}',
                f'SSTs {pct(ff, fb):+.1f}%, size {pct(sf, sb):+.1f}%')
        yb, yf = ycsb(BASE, 'ycsb_1t_r*'), ycsb(res, 'ycsb_f2_1t_r*')
        for w in sorted(set(yb) & set(yf)):
            ob, of = mean(r['ops_per_sec'] for r in yb[w]), mean(r['ops_per_sec'] for r in yf[w])
            row(f'{w} throughput (ops/s, n={len(yb[w])}/{len(yf[w])})', f'{ob:,.0f}', f'{of:,.0f}', f'{pct(of, ob):+.1f}%')
            pb, pf = mean(r['positive_lookup_pct'] for r in yb[w]), mean(r['positive_lookup_pct'] for r in yf[w])
            if pb is not None and pf is not None:
                row(f'{w} positive lookups (%)', f'{pb:.2f}', f'{pf:.2f}', f'{pf - pb:+.2f} pp')
            fb2, ff2 = mean(r['filter_probes_per_read'] for r in yb[w]), mean(r['filter_probes_per_read'] for r in yf[w])
            if fb2 and ff2:
                row(f'{w} filter checks per read', f'{fb2:.3f}', f'{ff2:.3f}', f'{pct(ff2, fb2):+.1f}%')

    # C3: memory
    if f2:
        head('C3. Memory (1 TB)', "F2Load's peak RSS is 0.12% of the dataset size with 1 KB pairs.")
        cmd = (f2[0] / 'phase1' / 'command.sh').read_text()
        size = int(re.search(r'--num=(\d+)', cmd).group(1)) * sum(
            int(re.search(r'--%s=(\d+)' % k, cmd).group(1)) for k in ('key_size', 'value_size'))
        rf = max(rss_kb(d / 'phase1' / 'time.txt') for d in f2) * 1024
        rb = max(rss_kb(d / 'time.txt') for d in base) * 1024
        row('peak RSS (GB)', f'{rb / GB:.2f}', f'{rf / GB:.2f}', f'F2Load = {100 * rf / size:.2f}% of the dataset')

    # C4: exact key preservation
    ex = runs(res, 'exact_1t')
    if ex:
        head('C4. Exact key preservation (1 TB)',
             'recovers 99.61% of the ingested keys on average, never generates a key that was not ingested, '
             'keeps YCSB C positive lookups within 0.3 pp of the baseline, and adds no loading time.')
        ks = [dict(l.split('=') for l in (d / 'keyset.txt').read_text().split()) for d in ex if (d / 'keyset.txt').exists()]
        if ks:
            row('ingested keys recovered (%)', '100.00', f'{mean(float(k["recovered_pct"]) for k in ks):.2f}',
                'min %.2f%%' % min(float(k['recovered_pct']) for k in ks))
            row('keys never ingested', '0', f'{max(int(k["extra"]) for k in ks)}', 'max over runs')
        yb, ye = ycsb(BASE, 'ycsb_1t_r*'), ycsb(res, 'ycsb_exact_1t_r*')
        if 'workloadc' in yb and 'workloadc' in ye:
            pb, pe = mean(r['positive_lookup_pct'] for r in yb['workloadc']), mean(r['positive_lookup_pct'] for r in ye['workloadc'])
            row('workloadc positive lookups (%)', f'{pb:.2f}', f'{pe:.2f}', f'{pe - pb:+.2f} pp')
        te = mean(float(manifest(d)['phase1_elapsed_sec']) for d in ex)
        if f2:
            tf = mean(float(manifest(d)['phase1_elapsed_sec']) for d in f2)
            row('F2Load loading time, off -> on (s)', f'{tf:.0f}', f'{te:.0f}', f'{pct(te, tf):+.1f}%')
    return 0


if __name__ == '__main__':
    sys.exit(main())
