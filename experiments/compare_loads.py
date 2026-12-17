#!/usr/bin/env python3
"""Compare a baseline load with an F2Load load of the same dataset.

  experiments/compare_loads.py BASELINE_OUT F2LOAD_OUT [YCSB_RUN_DIR]

BASELINE_OUT and F2LOAD_OUT are the output directories of load_baseline.sh and load_f2load.sh;
YCSB_RUN_DIR is a run_ycsb.py run over both DBs. Prints loading time, device writes, the LSM-tree
shape and YCSB results side by side, then the functional checks; exits 1 if any check fails."""
import json, re, sys
from pathlib import Path


def manifest(d):
    return dict(l.split('=', 1) for l in (d / 'manifest.txt').read_text().splitlines() if '=' in l)


def levels(log):
    """{level: (files, MB)} from the last levelstats table in a db_bench log."""
    tables = re.findall(r'Level Files Size\(MB\)\n-+\n((?:\s*\d+\s+\d+\s+\d+\n)+)', log.read_text(errors='replace'))
    return {int(l): (int(f), int(mb)) for l, f, mb in re.findall(r'(\d+)\s+(\d+)\s+(\d+)', tables[-1])} if tables else {}


def sysmon_writes(d):
    f = d / 'sysmon.json'
    return json.loads(f.read_text())['disk_write_bytes'] if f.exists() else None


def main():
    base, f2 = Path(sys.argv[1]), Path(sys.argv[2])
    ycsb = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    mb, mf = manifest(base), manifest(f2)
    checks = []
    t_base = float(mb['elapsed_sec'])
    t_f2 = float(mf['phase1_elapsed_sec'])   # loading time; the settle phase is reported separately
    t_settle = float(mf['phase2_elapsed_sec'])
    w_base = sysmon_writes(base)
    w_f2 = sum(sysmon_writes(f2 / p) or 0 for p in ('phase1', 'phase2'))
    print(f'{"":24}{"baseline":>14}{"F2Load":>14}')
    print(f'{"loading time (s)":24}{t_base:14.1f}{t_f2:14.1f}   speedup {t_base / t_f2:.1f}x')
    print(f'{"settle by RocksDB (s)":24}{"":14}{t_settle:14.1f}')
    if w_base:
        print(f'{"device writes (GB)":24}{w_base / 1e9:14.1f}{w_f2 / 1e9:14.1f}   reduction {100 * (1 - w_f2 / w_base):.1f}%')
    lb, lf = levels(base / 'stdout_stderr.log'), levels(f2 / 'phase2' / 'stdout_stderr.log')
    for l in sorted(set(lb) | set(lf)):
        (fb, sb), (ff, sf) = lb.get(l, (0, 0)), lf.get(l, (0, 0))
        if fb or ff:
            print(f'{"L%d files / MB" % l:24}{f"{fb} / {sb}":>14}{f"{ff} / {sf}":>14}')
    checks.append(('both loads finished', mb.get('exit_code') == '0' and mf.get('phase2_exit_code') == '0'))
    checks.append(('F2Load left no pending compaction', mf.get('pending_after_settle') == '0'))
    checks.append(('F2Load loads faster', t_f2 < t_base))
    if w_base:
        checks.append(('F2Load writes less to the device', w_f2 < w_base))
    deep = max((l for l in lb if lb[l][0]), default=None)
    checks.append(('same non-empty levels', {l for l in lb if lb[l][0]} == {l for l in lf if lf[l][0]}))
    if deep is not None and deep in lf:
        checks.append((f'L{deep} size within 10%', abs(lf[deep][1] - lb[deep][1]) <= 0.1 * lb[deep][1]))
    if ycsb:
        cells = {}
        for r in ycsb.rglob('result.json'):
            side = 'f2' if 'f2load' in str(r.parent.relative_to(ycsb)) else 'base'
            res = json.loads(r.read_text())
            cells.setdefault(res['workload'], {})[side] = res
        for w, c in sorted(cells.items()):
            b, f = c.get('base', {}), c.get('f2', {})
            ob, of = b.get('ops_per_sec') or 0, f.get('ops_per_sec') or 0
            print(f'{w + " (ops/s)":24}{ob:14,}{of:14,}   ' + (f'diff {100 * (of - ob) / ob:+.1f}%' if ob else ''))
            checks.append((f'{w} ran on both DBs', ob > 0 and of > 0))
    print()
    for name, ok in checks:
        print(f'  [{"ok" if ok else "FAIL"}] {name}')
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == '__main__':
    sys.exit(main())
