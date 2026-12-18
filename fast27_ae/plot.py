#!/usr/bin/env python3
"""Draws the paper's figures from the artifact's runs and prints their numbers next to the paper's.

  fast27_ae/plot.py [FIGURE...] [--results DIR]      FIGURE: fig02 fig03 fig05 fig08 fig09 fig10
                                                      fig11 fig12 fig13 fig14 memory (default: all)

F2Load numbers come from the runs of the run_fig*.sh scripts in --results (default
fast27_ae/results). Baseline numbers come from the evaluator's own baseline runs there when
BASELINE=run produced them, and otherwise from our runs in fast27_ae/baseline_logs. Figures are
written to <results>/figures/<figure>.png; a figure whose runs are missing is skipped.
Needs matplotlib for the PNGs; the tables are printed without it.
"""
import argparse, glob, gzip, json, re, statistics, sys
from pathlib import Path

AE = Path(__file__).resolve().parent
OURS = AE / 'baseline_logs'
R = None   # results directory

GIB = 1024 ** 3


# ---------- reading runs ----------
def read(p):
    p = Path(p)
    if p.exists():
        return p.read_text(errors='replace')
    if Path(str(p) + '.gz').exists():
        return gzip.open(str(p) + '.gz', 'rt', errors='replace').read()
    return ''


def kv(text, key):
    m = re.findall(rf'^{key}=([^\s]+)', text, re.M)
    return m[-1] if m else None


def done(d):
    return 'LOAD_DONE rc=0' in read(Path(d) / 'driver.log')


def runs(pattern):
    """Finished runs matching a run name pattern (e.g. baseline_1kb_1tb_r*): the evaluator's in the results
    directory, or, for baseline runs the evaluator did not make, ours in fast27_ae/baseline_logs."""
    mine = [Path(d) for d in sorted(glob.glob(str(R / pattern))) if done(d)]
    if mine or pattern.startswith('f2load'):
        return mine, 'yours'
    return [Path(d) for d in sorted(glob.glob(str(OURS / pattern)))], 'ours'


def base_elapsed(d):
    m = read(d / 'manifest.txt')
    v = kv(m, 'elapsed_sec') or kv(m, 'loading_elapsed_sec')
    if v is None:
        x = re.search(r'LOAD_DONE rc=0 elapsed=([\d.]+)', read(d / 'driver.log'))
        v = x and x.group(1)
    return float(v)


def f2_elapsed(d):
    return float(kv(read(d / 'manifest.txt'), 'phase1_elapsed_sec'))


def stdout(d):
    t = read(d / 'stdout_stderr.log')
    return t or read(d / 'phase1' / 'stdout_stderr.log')


def rocksdb_writes_gb(text):
    """Bytes the baseline's flushes and compactions wrote (RocksDB's cumulative counters)."""
    c = re.findall(r'Cumulative compaction: ([\d.]+) GB write', text)
    f = re.findall(r'Flush\(GB\): cumulative ([\d.]+)', text)
    return float(c[-1]) + float(f[-1])


def device_writes_gb(d):
    """Bytes F2Load wrote to the device in both phases (lib/sysmon.py)."""
    tot = 0
    for ph in ('phase1', 'phase2'):
        try:
            tot += json.loads(read(d / ph / 'sysmon.json')).get('disk_write_bytes', 0)
        except ValueError:
            return None
    return tot / 1e9


def levels(text):
    """Last levelstats table: {level: (files, MB)}."""
    blocks = text.split('Level Files Size(MB)')
    if len(blocks) < 2:
        return {}
    out = {}
    for line in blocks[-1].splitlines()[2:]:
        m = re.match(r'\s+(\d+)\s+(\d+)\s+(\d+)\s*$', line)
        if not m:
            break
        out[int(m.group(1))] = (int(m.group(2)), int(m.group(3)))
    return out


def base_levels(d):
    return levels(stdout(d))


def f2_levels(d):
    return levels(read(d / 'phase2' / 'stdout_stderr.log'))


def peak_rss_gb(d, phase='phase1'):
    m = re.search(r'Maximum resident set size \(kbytes\): (\d+)', read(d / phase / 'time.txt'))
    return int(m.group(1)) * 1024 / 1e9


def dataset_bytes(d):
    m = re.search(r'key=(\d+) value=(\d+) num=(\d+)', read(d / 'manifest.txt'))
    return int(m.group(3)) * (int(m.group(1)) + int(m.group(2)))


def ycsb(d, db, wl):
    """YCSB result of one workload on run directory d (ycsb/<run>/<db>__<workload> next to it)."""
    if d.parent == OURS:
        db = 'baseline'
    f = d.parent / 'ycsb' / d.name / f'{db}__{wl}' / 'result.json'
    if f.exists():
        r = json.loads(f.read_text())
        if r.get('exit_code') == 0:
            return r
    return None


def ycsb_all(dirs, db, wl):
    return [r for r in (ycsb(d, db, wl) for d in dirs) if r]


def base_ycsb(pattern, wl):
    """Baseline YCSB results: the evaluator's runs when they have this workload, else ours."""
    mine = ycsb_all([Path(d) for d in sorted(glob.glob(str(R / pattern)))], 'baseline', wl)
    if mine:
        return mine, 'yours'
    return ycsb_all([Path(d) for d in sorted(glob.glob(str(OURS / pattern)))], 'baseline', wl), 'ours'


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def fmt(x, d=1):
    return '-' if x is None else f'{x:,.{d}f}'


def table(title, head, rows, src=None):
    print(f'\n== {title} ==')
    w = [max(len(str(r[i])) for r in [head] + rows) for i in range(len(head))]
    for r in [head] + rows:
        print('  ' + '  '.join(str(c).rjust(w[i]) if i else str(c).ljust(w[i]) for i, c in enumerate(r)))
    if src:
        print(f'  baseline source: {src}')


# ---------- drawing ----------
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size': 9, 'axes.titlesize': 9, 'axes.labelsize': 9, 'xtick.labelsize': 9,
                         'ytick.labelsize': 9, 'legend.fontsize': 9, 'figure.titlesize': 9, 'hatch.linewidth': 0.8})
except ImportError:
    plt = None

BASE_C, F2_C, ALT_C = '#4C72B0', '#DD8452', '#55A868'
# Stage colors of the time breakdowns (Figures 2c and 9), from Paul Tol's muted scheme
STAGE_C = {'sort': '#332288', 'read': '#88CCEE', 'merge': '#44AA99', 'SST build': '#117733', 'write': '#DDCC77',
           'compress': '#999933', 'decompress': '#AA4499', 'other': '#DDDDDD',
           'PLR fit': '#CC6677', 'register': '#882255', 'split': '#6699CC', 'commit': '#661100'}


def style(system):
    """Baseline: filled with a black edge. F2Load: hollow with a colored edge and //// hatching."""
    if system == 'Baseline':
        return dict(color=BASE_C, edgecolor='black', linewidth=0.8)
    if system == 'F2Load':
        return dict(color='white', edgecolor=F2_C, hatch='////', linewidth=0.8)
    return dict(color=ALT_C, edgecolor='black', linewidth=0.8, hatch='..')


def bars(ax, labels, series, ylabel, title, log=False):
    """series: [(system, [values], [(lo, hi)] or None)]"""
    n = len(series)
    width = 0.8 / n
    for k, (system, vals, rng) in enumerate(series):
        xs = [i + (k - (n - 1) / 2) * width for i in range(len(labels))]
        v = [0 if x is None else x for x in vals]
        err = None
        if rng:
            err = [[max(0, (vals[i] or 0) - (rng[i][0] if rng[i] else 0)) for i in range(len(v))],
                   [max(0, (rng[i][1] if rng[i] else 0) - (vals[i] or 0)) for i in range(len(v))]]
        ax.bar(xs, v, width, label=system, yerr=err, capsize=2, error_kw=dict(lw=0.8), **style(system))
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc='center')
    if log:
        ax.set_yscale('log')
    else:
        ax.set_ylim(bottom=0)


def dots(ax, labels, series, ylabel, title, log=False):
    """One marker per run, as in the paper's fidelity figures. series: [(system, [[values of each run]
    for each label])]. Baseline runs are filled diamonds with a black edge, F2Load runs orange crosses."""
    for k, (system, per) in enumerate(series):
        first = True
        for i, vals in enumerate(per):
            vals = [v for v in vals if v is not None]
            c = i + (k - 0.5) * 0.4
            xs = [c + (j - (len(vals) - 1) / 2) * 0.06 for j in range(len(vals))]
            m = (dict(marker='D', color=BASE_C, markeredgecolor='black', markeredgewidth=0.5, markersize=4)
                 if system == 'Baseline' else dict(marker='x', color=F2_C, markersize=5, markeredgewidth=1.2))
            ax.plot(xs, vals, linestyle='none', label=system if first else None, **m)
            first = first and not vals
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels)
    ax.set_xlim(-0.6, len(labels) - 0.4)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc='center')
    if log:
        ax.set_yscale('log')
    else:
        ax.set_ylim(bottom=0)


SAVED = []   # figures written in this run, listed at the end


def save(fig, name, title, legend=None):
    """legend: (handles, labels, ncol) to replace the legend collected from the axes"""
    if fig is None:
        return
    fig.suptitle(title, y=0.99)
    h, l = [], []
    for ax in fig.axes:
        for hh, ll in zip(*ax.get_legend_handles_labels()):
            if ll not in l:
                h.append(hh); l.append(ll)
    ncol = min(len(l), 6)
    if legend:
        h, l, ncol = legend
    if h:
        fig.legend(h, l, loc='upper center', ncol=ncol, bbox_to_anchor=(0.5, 0.95), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    out = R / 'figures'
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / f'{name}.png', dpi=200)
    plt.close(fig)
    print(f'  -> {out / name}.png')
    SAVED.append(f'{name}.png')


def figure(ncols, nrows=1, w=3.2, h=2.6):
    if plt is None:
        return None, None
    fig, axes = plt.subplots(nrows, ncols, figsize=(w * ncols, h * nrows + 0.5), squeeze=False)
    return fig, axes


def rng(xs):
    xs = [x for x in xs if x is not None]
    return (min(xs), max(xs)) if xs else None


# ---------- figures ----------
SIZES = ['500gb', '1tb', '2tb', '4tb', '8tb']
SLAB = {'500gb': '500 GB', '1tb': '1 TB', '2tb': '2 TB', '4tb': '4 TB', '8tb': '8 TB'}
KVLAB = {'1kb': '1 KB', '91b': '91 B'}
# The 91 B 8 TB baseline is not loaded (it takes over a day): its loading time and disk writes are
# projected from 2 TB and 4 TB, growing by the same factor from 4 TB to 8 TB as from 2 TB to 4 TB.
PROJECTED = {('91b', '8tb')}


def project(v2, v4):
    return v4 * v4 / v2 if v2 and v4 else None


def fig02():
    rows = []
    a = {}
    for kv_ in ('1kb', '91b'):
        for s in SIZES:
            ds, src = runs(f'baseline_{kv_}_{s}_r*')
            a[kv_, s] = mean([base_elapsed(d) / 3600 for d in ds])
            if (kv_, s) in PROJECTED:
                a[kv_, s], src = project(a[kv_, '2tb'], a[kv_, '4tb']), 'projected'
            rows.append([f'{KVLAB[kv_]} {SLAB[s]}', fmt(a[kv_, s], 2), src])
    table('Figure 2a',
          ['config', 'hours', 'source'], rows)
    b = {}
    for c in ('1kb_1tb', '1kb_1tb_lz4', '91b_1tb', '91b_1tb_lz4'):
        ds, src = runs(f'baseline_{c}_r*')
        b[c] = mean([base_elapsed(d) / 60 for d in ds])
    table('Figure 2b',
          ['config', 'minutes'], [[c, fmt(v)] for c, v in b.items()])
    stages = ['read_us', 'merge_us', 'sst_build_us', 'write_us', 'compress_us', 'decompress_us', 'other_us']
    c_ = {}
    for c in ('1kb_1tb', '1kb_1tb_lz4', '91b_1tb', '91b_1tb_lz4'):
        ds, src = runs(f'baseline_profile_{c}_r*')
        if not ds:
            continue
        t = read(ds[0] / 'compaction_breakdown_summary.tsv').splitlines()
        vals = {l.split('\t')[1]: float(l.split('\t')[3]) / 60 for l in t[1:] if l.startswith('all\t')}
        c_[c] = [vals.get(s, 0) for s in stages]
    table('Figure 2c',
          ['config'] + [s[:-3] + ' min' for s in stages], [[c] + [fmt(x) for x in v] for c, v in c_.items()])
    if plt is None:
        return
    # laid out as in the paper: (a) and (b) on top, (c) across the bottom
    fig = plt.figure(figsize=(9.6, 5.6))
    g = fig.add_gridspec(2, 3)
    axa, axb, axc = fig.add_subplot(g[0, :2]), fig.add_subplot(g[0, 2]), fig.add_subplot(g[1, :])
    # (a) 1 KB pairs, measured up to 8 TB and estimated beyond it with the 4 TB -> 8 TB growth
    meas = [s for s in SIZES if a['1kb', s]]
    est = []
    if len(meas) >= 2:
        f = a['1kb', meas[-1]] / a['1kb', meas[-2]]
        est = [(f'{2 ** k * 8} TB', a['1kb', meas[-1]] * f ** k) for k in (1, 2)] if meas[-1] == '8tb' else []
    labs = [SLAB[s] for s in meas] + [l for l, _ in est]
    axa.bar(range(len(meas)), [a['1kb', s] for s in meas], 0.6, label='Measured', **style('Baseline'))
    axa.bar(range(len(meas), len(labs)), [v for _, v in est], 0.6, color=BASE_C, alpha=0.35, edgecolor='black',
            linestyle='--', linewidth=0.8, label='Estimated')
    axa.set_xticks(range(len(labs))); axa.set_xticklabels(labs); axa.set_yscale('log')
    axa.set_xlabel('Dataset size (1 KB pairs)'); axa.set_ylabel('Loading time (h, log)'); axa.set_title('(a) By dataset size')
    # (b) KV size without and with compression
    xs = range(2)
    axb.bar([x - 0.2 for x in xs], [(b['1kb_1tb'] or 0) / 60, (b['91b_1tb'] or 0) / 60], 0.4, label='Without compression',
            **style('Baseline'))
    axb.bar([x + 0.2 for x in xs], [(b['1kb_1tb_lz4'] or 0) / 60, (b['91b_1tb_lz4'] or 0) / 60], 0.4,
            label='With compression (lz4)', color=ALT_C, edgecolor='black', linewidth=0.8, hatch='..')
    axb.set_xticks(list(xs)); axb.set_xticklabels(['1 KB', '91 B']); axb.set_ylim(bottom=0)
    axb.set_xlabel('KV size (1 TB)'); axb.set_ylabel('Loading time (h)'); axb.set_title('(b) By KV size and compression')
    # (c) cumulative compaction time: CPU stages, then I/O (read + write, hatched)
    parts = [('SST build', ['sst_build_us']), ('merge', ['merge_us']), ('compress', ['compress_us', 'decompress_us']),
             ('other', ['other_us']), ('I/O', ['read_us', 'write_us'])]
    names = {'1kb_1tb': '1 KB', '1kb_1tb_lz4': '1 KB lz4', '91b_1tb': '91 B', '91b_1tb_lz4': '91 B lz4'}
    rows_c = list(c_)[::-1]
    left = [0] * len(rows_c)
    for lab, keys in parts:
        v = [sum(c_[c][stages.index(k)] for k in keys) / 60 for c in rows_c]
        axc.barh(range(len(rows_c)), v, 0.6, left=left, label='compression' if lab == 'compress' else lab,
                 color='white' if lab == 'I/O' else STAGE_C[lab], edgecolor='black', linewidth=0.5,
                 hatch='////' if lab == 'I/O' else None)
        left = [x + y for x, y in zip(left, v)]
    axc.set_yticks(range(len(rows_c))); axc.set_yticklabels([names[c] for c in rows_c]); axc.set_xlim(left=0)
    axc.set_xlabel('Cumulative compaction time (h)'); axc.set_ylabel('Configuration (1 TB)')
    axc.set_title('(c) Compaction time by stage')
    save(fig, 'fig02', 'Figure 2: Dataset loading cost (baseline)')


def fig03():
    rows, vals = [], {}
    for name, pattern in (('Baseline', 'baseline_1kb_1tb_r*'), ('Flush-only', 'flushonly_1kb_1tb_r*'), ('Fillseq', 'fillseq_1kb_1tb_r*')):
        ds, src = runs(pattern)
        yc, _ = base_ycsb(pattern, 'workloadc'); ya, _ = base_ycsb(pattern, 'workloada')
        lv = [base_levels(d) for d in ds]
        v = dict(load=mean([base_elapsed(d) / 60 for d in ds]),
                 size=mean([sum(mb for _, mb in l.values()) / 1024 for l in lv]),
                 tput=mean([r['ops_per_sec'] / 1e3 for r in yc]), filt=mean([r['filter_probes_per_read'] for r in yc]),
                 pos=mean([r['positive_lookup_pct'] for r in yc]),
                 cw=mean([r['compact_write_bytes'] / 1e9 for r in ya]))
        vals[name] = v
        rows.append([name, fmt(v['load']), fmt(v['size']), fmt(v['tput']), fmt(v['filt'], 2), fmt(v['pos'], 1), fmt(v['cw']), src])
    table('Figure 3',
          ['system', 'load min', 'DB GB', 'C Kops/s', 'C filters/lookup', 'C positive %', 'A compaction GB', 'source'], rows)
    fig, ax = figure(4)
    if fig is None:
        return
    names = list(vals)
    # the panels of the paper's Figure 3 (loading time and YCSB A compaction writes are in the table)
    for k, (key, yl, t, log) in enumerate([('size', 'Dataset size (GB)', '(a) Dataset size', False),
                                           ('tput', 'Throughput (Kops/s)', '(b) Throughput', False),
                                           ('pos', 'Positive lookups (%)', '(c) Positive lookups', False),
                                           ('filt', 'Filter checks per lookup, log', '(d) Filter checks', True)]):
        for i, n in enumerate(names):
            ax[0][k].bar([i], [vals[n][key] or 0], 0.6, label=n, **(style('Baseline') if n == 'Baseline' else
                         dict(color='white', edgecolor=[ALT_C, F2_C][i - 1], hatch=['..', 'xx'][i - 1], linewidth=0.8)))
        ax[0][k].set_xticks(range(len(names))); ax[0][k].set_xticklabels(names)
        ax[0][k].set_xlabel('Loading method'); ax[0][k].set_ylabel(yl); ax[0][k].set_title(t)
        if log:
            ax[0][k].set_yscale('log')
        else:
            ax[0][k].set_ylim(bottom=0)
    save(fig, 'fig03', 'Figure 3: Loading alternatives (1 TB, 1 KB pairs)')


def fig05():
    cfgs = [('Baseline', '1kb_1tb'), ('Record count', '1kb_4tb'), ('Key uniqueness', '1kb_1tb_uniq25'),
            ('Level multiplier', '1kb_1tb_l1-256mb-x4'), ('Compression', '1kb_1tb_lz4')]
    rows, t, f = [], [], []
    for lab, c in cfgs:
        rs, src = base_ycsb(f'baseline_{c}_r*', 'workloadc')
        t.append(mean([r['ops_per_sec'] / 1e3 for r in rs])); f.append(mean([r['filter_probes_per_read'] for r in rs]))
        rows.append([lab, fmt(t[-1]), fmt(f[-1], 2), len(rs), src])
    table('Figure 5',
          ['config', 'Kops/s', 'filters/lookup', 'runs', 'source'], rows)
    fig, ax = figure(2)
    if fig is None:
        return
    labs = [l for l, _ in cfgs]
    bars(ax[0][0], labs, [('Baseline', t, None)], 'Throughput (Kops/s)', '(a) Throughput')
    bars(ax[0][1], labs, [('Baseline', f, None)], 'Filter checks per lookup', '(b) Filter checks per lookup')
    for a in ax[0]:
        a.set_xlabel('Loading configuration')
        a.tick_params(axis='x', rotation=30)
        for lab in a.get_xticklabels():
            lab.set_horizontalalignment('right')
    save(fig, 'fig05', 'Figure 5: YCSB C under different loading configurations (baseline)')


def fig08():
    res = {}
    rows = []
    for kv_ in ('1kb', '91b'):
        for s in SIZES:
            ds, src = runs(f'baseline_{kv_}_{s}_r*')
            fs, _ = runs(f'f2load_{kv_}_{s}_r*')
            b = mean([base_elapsed(d) for d in ds]); f = mean([f2_elapsed(d) for d in fs])
            bw = mean([rocksdb_writes_gb(stdout(d)) for d in ds]); fw = mean([device_writes_gb(d) for d in fs])
            if (kv_, s) in PROJECTED:
                b2, b4 = res[kv_, '2tb'], res[kv_, '4tb']
                b, bw, src = project(b2[0], b4[0]), project(b2[2], b4[2]), 'projected'
            res[kv_, s] = (b, f, bw, fw)
            rows.append([f'{KVLAB[kv_]} {SLAB[s]}', fmt(b and b / 60), fmt(f and f / 60, 2), fmt(b / f if b and f else None),
                         fmt(bw, 0), fmt(fw, 0), fmt(100 * (1 - fw / bw) if bw and fw else None), src])
    table('Figure 8',
          ['config', 'baseline min', 'F2Load min', 'speedup', 'baseline GB written', 'F2Load GB written', 'write reduction %',
           'baseline source'], rows)
    fig, ax = figure(2)
    if fig is None:
        return
    for k, (kv_, t) in enumerate((('1kb', '(a) 1 KB pairs'), ('91b', '(b) 91 B pairs'))):
        bars(ax[0][k], [SLAB[s] for s in SIZES],
             [('Baseline', [None if (kv_, s) in PROJECTED else res[kv_, s][0] and res[kv_, s][0] / 3600
                            for s in SIZES], None),
              ('F2Load', [res[kv_, s][1] and res[kv_, s][1] / 3600 for s in SIZES], None)],
             'Loading time (h)', t)
        for i, s in enumerate(SIZES):   # a projected baseline: light fill with a dashed edge
            if (kv_, s) in PROJECTED and res[kv_, s][0]:
                ax[0][k].bar([i - 0.2], [res[kv_, s][0] / 3600], 0.4, color=BASE_C, alpha=0.35, edgecolor='black',
                             linestyle='--', linewidth=0.8, label='Baseline (projected)')
                ax[0][k].autoscale(axis='y'); ax[0][k].set_ylim(bottom=0)
        ax[0][k].set_xlabel('Dataset size')
    save(fig, 'fig08', 'Figure 8: Dataset loading time by dataset and KV size')




def fig09():
    ds, src = runs('baseline_profile_1kb_1tb_r*')
    fs, _ = runs('f2load_timing_1kb_1tb_r*')
    if not ds or not fs:
        print('\n== Figure 9 ==\n  missing runs (run_fig09.sh)'); return
    fl = {l.split('\t')[0]: float(l.split('\t')[4]) for l in read(ds[0] / 'flush_breakdown_summary.tsv').splitlines()[1:]}
    co = {l.split('\t')[1]: float(l.split('\t')[5]) for l in read(ds[0] / 'compaction_breakdown_summary.tsv').splitlines()[1:]
          if l.startswith('all\t')}
    t = read(fs[0] / 'phase1' / 'stdout_stderr.log')
    p1 = dict((k, float(v)) for k, v in re.findall(r'(\w+)=([\d.]+)s', re.search(r'Phase 1 breakdown:.*', t).group(0)))
    nv = int(re.search(r'L0 visible window final: queued=(\d+)', t).group(1))
    refill = float(re.search(r'L0 visible window final: .*refill=([\d.]+)s', t).group(1))
    bg = re.search(r'BG virtual compaction breakdown: (.*)', t).group(1)
    g = dict((k, float(v)) for k, v in re.findall(r'(\w+)=([\d.]+)s', bg))
    jobs = int(re.search(r'jobs=(\d+)', bg).group(1))
    reg = {'sort': p1['sort'], 'PLR fit': p1['plr_fit'], 'register': refill + p1.get('addfile', 0) + p1.get('regbuild', 0)}
    reg = {k: 1e3 * v / nv for k, v in reg.items()}
    vc = {'merge': g['merge'], 'split': g['split'], 'commit': g['log_apply'] + g['edit_build'],
          'other': g['total'] - g['merge'] - g['split'] - g['log_apply'] - g['edit_build'] - g['mutex_wait']}
    vc = {k: 1e3 * v / jobs for k, v in vc.items()}
    flush = {'sort': fl['sort_us'], 'SST build': fl['sst_build_us'], 'write': fl['write_us'], 'other': fl['other_us'] + fl.get('compress_us', 0)}
    comp = {'read': co['read_us'], 'merge': co['merge_us'], 'SST build': co['sst_build_us'], 'write': co['write_us'],
            'other': co['other_us'] + co.get('compress_us', 0) + co.get('decompress_us', 0)}
    table('Figure 9', ['operation', 'stages (ms)', 'total ms'],
          [['baseline flush', ' '.join(f'{k}={v:.2f}' for k, v in flush.items()), fmt(sum(flush.values()), 2)],
           ['F2Load vSST registration', ' '.join(f'{k}={v:.3f}' for k, v in reg.items()), fmt(sum(reg.values()), 3)],
           ['baseline compaction', ' '.join(f'{k}={v:.1f}' for k, v in comp.items()), fmt(sum(comp.values()), 1)],
           ['F2Load virtual compaction', ' '.join(f'{k}={v:.3f}' for k, v in vc.items()), fmt(sum(vc.values()), 3)]], src)
    fig, ax = figure(2)
    if fig is None:
        return
    for k, pairs in enumerate(((('Baseline', flush), ('F2Load', reg)), (('Baseline', comp), ('F2Load', vc)))):
        # F2Load's bar is too small to see next to the baseline's, so it is also drawn in an inset
        # with its own scale, as in the paper
        inset = ax[0][k].inset_axes([0.68, 0.38, 0.2, 0.55])
        for i, (system, parts) in enumerate(pairs):
            for a, x in ((ax[0][k], i),) + (((inset, 0),) if system == 'F2Load' else ()):
                bottom = 0
                for stage, v in parts.items():
                    a.bar([x], [v], 0.6, bottom=bottom, color=STAGE_C[stage], edgecolor='black',
                          linewidth=0.5, hatch='////' if system == 'F2Load' else None, label=stage if a is not inset else None)
                    bottom += v
        inset.set_xticks([]); inset.set_xlim(-0.6, 0.6); inset.set_ylim(bottom=0); inset.set_ylabel('ms')
        ax[0][k].set_ylim(bottom=0)
        ax[0][k].set_xticks([0, 1]); ax[0][k].set_xticklabels(['Flush', 'vSST registration'] if k == 0 else ['Compaction', 'Virtual compaction'])
        ax[0][k].set_xlabel('Operation'); ax[0][k].set_ylabel('Time per operation (ms)')
        ax[0][k].set_title('(a) Flush' if k == 0 else '(b) Compaction')
    # legend: the baseline's stages in the first row, F2Load's own (hatched) in the second
    from matplotlib.patches import Patch
    rows = [['sort', 'read', 'merge', 'SST build', 'write', 'other'], ['PLR fit', 'register', 'split', 'commit', None, None]]
    patch = lambda st, f2: (Patch(facecolor=STAGE_C[st], edgecolor='black', linewidth=0.5, hatch='////' if f2 else None)
                            if st else Patch(alpha=0))
    h = [patch(rows[r][c], r == 1) for c in range(6) for r in range(2)]   # legend fills column by column
    l = [rows[r][c] or '' for c in range(6) for r in range(2)]
    save(fig, 'fig09', 'Figure 9: Time breakdown of flush and compaction vs. F2Load', legend=(h, l, 6))


def fig10():
    ds, src = runs('baseline_1kb_1tb_r*')
    fs, _ = runs('f2load_1kb_1tb_r*')
    if not fs:
        print('\n== Figure 10 ==\n  missing runs (run_fig10_11.sh)'); return
    bl = [base_levels(d) for d in ds]; fl = [f2_levels(d) for d in fs]
    lv = sorted({k for l in bl + fl for k, v in l.items() if v[0]})
    rows = []
    for k in lv:
        bs = [l.get(k, (0, 0))[1] / 1024 for l in bl]; fsz = [l.get(k, (0, 0))[1] / 1024 for l in fl]
        bn = [l.get(k, (0, 0))[0] for l in bl]; fn = [l.get(k, (0, 0))[0] for l in fl]
        rows.append([f'L{k}', fmt(mean(bs)), fmt(mean(fsz)), fmt(100 * (mean(fsz) / mean(bs) - 1) if mean(bs) else None, 2),
                     fmt(mean(bn), 0), fmt(mean(fn), 0)])
    tb = mean([sum(v[0] for v in l.values()) for l in bl]); tf = mean([sum(v[0] for v in l.values()) for l in fl])
    rows.append(['total SSTs', '', '', '', fmt(tb, 0), fmt(tf, 0)])
    table('Figure 10',
          ['level', 'baseline GB', 'F2Load GB', 'diff %', 'baseline SSTs', 'F2Load SSTs'], rows, src)
    fig, ax = figure(2)
    if fig is None:
        return
    labs = [f'L{k}' for k in lv]
    for j, (idx, yl, t) in enumerate(((1, 'Size (GB)', '(a) Level size'), (0, 'SST count', '(b) SST count'))):
        div = 1024 if idx == 1 else 1
        series = [(system, [[l.get(k, (0, 0))[idx] / div for l in ls] for k in lv])
                  for system, ls in (('Baseline', bl), ('F2Load', fl))]
        dots(ax[0][j], labs, series, yl + ', log', t, log=True)
        ax[0][j].set_xlabel('Level')
    save(fig, 'fig10', 'Figure 10: Final LSM-tree states (1 TB, 1 KB pairs)')


WL = ['workloada', 'workloadb', 'workloadc', 'workloadd', 'workloade', 'workloadf', 'mixgraph']
WLAB = ['A', 'B', 'C', 'D', 'E', 'F', 'Mix.']
METRICS = [('ops_per_sec', 1e3, 'Throughput (Kops/s)', '(a) Throughput'),
           ('positive_lookup_pct', 1, 'Positive lookups (%)', '(b) Positive lookups'),
           ('filter_probes_per_read', 1, 'Filter checks per lookup', '(c) Filter checks per lookup'),
           ('compact_write_bytes', 1e9, 'Compaction writes (GB)', '(d) Compaction writes')]


def fig11():
    fs, _ = runs('f2load_1kb_1tb_r*')
    if not ycsb_all(fs, 'f2load', 'workloada'):
        print('\n== Figure 11 ==\n  missing runs (run_fig10_11.sh)'); return
    data = {}
    rows = []
    src = None
    for w in WL:
        b, src = base_ycsb('baseline_1kb_1tb_r*', w)
        f = ycsb_all(fs, 'f2load', w)
        data[w] = (b, f)
        bt = mean([r['ops_per_sec'] for r in b]); ft = mean([r['ops_per_sec'] for r in f])
        rows.append([w, fmt(bt and bt / 1e3), fmt(ft and ft / 1e3), fmt(100 * (ft / bt - 1) if bt and ft else None),
                     fmt(mean([r['positive_lookup_pct'] for r in b]), 2), fmt(mean([r['positive_lookup_pct'] for r in f]), 2),
                     fmt(mean([r['filter_probes_per_read'] for r in b]), 3), fmt(mean([r['filter_probes_per_read'] for r in f]), 3),
                     fmt(mean([r['compact_write_bytes'] / 1e9 for r in b])), fmt(mean([r['compact_write_bytes'] / 1e9 for r in f])),
                     f'{len(b)}/{len(f)}'])
    table('Figure 11',
          ['workload', 'base Kops/s', 'F2 Kops/s', 'diff %', 'base pos %', 'F2 pos %', 'base filt', 'F2 filt',
           'base comp GB', 'F2 comp GB', 'runs'], rows, src)
    fig, ax = figure(2, 2, w=4.2)
    if fig is None:
        return
    for k, (key, div, yl, t) in enumerate(METRICS):
        a = ax[k // 2][k % 2]
        series = [(system, [[r[key] / div if r[key] is not None else None for r in data[w][j]] for w in WL])
                  for j, system in enumerate(('Baseline', 'F2Load'))]
        dots(a, WLAB, series, yl, t)
        a.set_xlabel('Workload')
    save(fig, 'fig11', 'Figure 11: Workload behavior on baseline and F2Load datasets')


def fig12():
    es, _ = runs('f2load_exact_1kb_1tb_r*')
    if not es:
        print('\n== Figure 12 ==\n  missing runs (run_fig12.sh)'); return
    rows = []
    for d in es:
        t = read(d / 'keyset.txt')
        g = dict(re.findall(r'(\w+)[=:]\s*([\d.]+)', t))
        rows.append([d.name, g.get('recovered_pct', '-'), g.get('extra', '-'), fmt(f2_elapsed(d) / 60, 2)])
    table('Figure 12, key sets',
          ['run', 'recovered %', 'extra keys', 'load min'], rows)
    data, rows = {}, []
    for w in ('workloadc', 'mixgraph'):
        b, src = base_ycsb('baseline_1kb_1tb_r*', w)
        f = ycsb_all(es, 'f2load', w)
        data[w] = (b, f)
        bp = mean([r['positive_lookup_pct'] for r in b]); fp = mean([r['positive_lookup_pct'] for r in f])
        rows.append([w, fmt(bp, 2), fmt(fp, 2), fmt(fp - bp if bp is not None and fp is not None else None, 2),
                     fmt(mean([r['ops_per_sec'] / 1e3 for r in b])), fmt(mean([r['ops_per_sec'] / 1e3 for r in f])), src])
    table('Figure 12, workloads',
          ['workload', 'base pos %', 'F2 pos %', 'diff pp', 'base Kops/s', 'F2 Kops/s', 'baseline source'], rows)
    fig, ax = figure(3)
    if fig is None:
        return
    for k, (key, div, yl, t) in enumerate((METRICS[0], METRICS[1], ('filter_probes_per_read', 1, 'Filter checks per lookup',
                                                                    '(c) Filter checks per lookup'))):
        series = [(system, [[r[key] / div for r in data[w][j]] for w in data])
                  for j, system in enumerate(('Baseline', 'F2Load'))]
        dots(ax[0][k], ['YCSB C', 'MixGraph'], series, yl, t)
        ax[0][k].set_xlabel('Workload')
    save(fig, 'fig12', 'Figure 12: Workload behavior with exact key preservation')


F13 = [('Reference', '1kb_1tb'), ('91 B', '91b_1tb'), ('10 KB', '10kb_1tb'), ('2 TB', '1kb_2tb'), ('4 TB', '1kb_4tb'), ('8 TB', '1kb_8tb'),
       ('Uniq. 25%', '1kb_1tb_uniq25'), ('Uniq. 50%', '1kb_1tb_uniq50'), ('Uniq. 100%', '1kb_1tb_uniq100'),
       ('lz4', '1kb_1tb_lz4'), ('256 MB×4', '1kb_1tb_l1-256mb-x4'), ('1024 MB×10', '1kb_1tb_l1-1gb')]


def fig13():
    data, rows = {}, []
    for lab, c in F13:
        fs, _ = runs(f'f2load_exact_{c}_r*')
        if not fs:
            continue
        for w in ('workloadc', 'workloada'):
            b, src = base_ycsb(f'baseline_{c}_r*', w)
            f = ycsb_all(fs, 'f2load', w)
            data[lab, w] = (b, f)
        bc, fc = data[lab, 'workloadc']; ba, fa = data[lab, 'workloada']
        d = lambda x, y: fmt(100 * (y / x - 1) if x and y else None)
        btc, ftc = mean([r['ops_per_sec'] for r in bc]), mean([r['ops_per_sec'] for r in fc])
        bta, fta = mean([r['ops_per_sec'] for r in ba]), mean([r['ops_per_sec'] for r in fa])
        bcw, fcw = mean([r['compact_write_bytes'] for r in ba]), mean([r['compact_write_bytes'] for r in fa])
        rows.append([lab, d(btc, ftc), fmt(mean([r['positive_lookup_pct'] for r in bc]), 1),
                     fmt(mean([r['positive_lookup_pct'] for r in fc]), 1), d(bta, fta), d(bcw, fcw),
                     f'{len(bc)}/{len(fc)}', src])
    if not rows:
        print('\n== Figure 13 ==\n  missing runs (run_fig13.sh)'); return
    table('Figure 13',
          ['config', 'C tput diff %', 'C base pos %', 'C F2 pos %', 'A tput diff %', 'A comp diff %', 'runs', 'baseline source'], rows)
    if plt is None:
        return
    # laid out as in the paper: YCSB C on the left, YCSB A on the right, one parameter group per block
    groups = [('KV size', [('91 B', '91 B'), ('1 KB', 'Reference'), ('10 KB', '10 KB')]),
              ('Dataset size', [('1 TB', 'Reference'), ('2 TB', '2 TB'), ('4 TB', '4 TB'), ('8 TB', '8 TB')]),
              ('Key uniq.', [('25%', 'Uniq. 25%'), ('50%', 'Uniq. 50%'), ('63%', 'Reference'), ('100%', 'Uniq. 100%')]),
              ('Compr.', [('Off', 'Reference'), ('On', 'lz4')]),
              ('Levels', [('256 MB×4', '256 MB×4'), ('256 MB×10', 'Reference'), ('1024 MB×10', '1024 MB×10')])]
    xs, ticks, centers, x = [], [], [], 0
    for name, members in groups:
        start = x
        for tick, lab in members:
            xs.append((x, lab)); ticks.append(tick); x += 1
        centers.append(((start + x - 1) / 2, name)); x += 0.8
    panels = [[('workloadc',) + METRICS[0], ('workloadc', 'filter_probes_per_read', 1, 'Filter checks per lookup', ''),
               ('workloadc',) + METRICS[1]],
              [('workloada',) + METRICS[0], ('workloada', 'filter_probes_per_read', 1, 'Filter checks per lookup', ''),
               ('workloada',) + METRICS[3]]]
    fig, ax = plt.subplots(3, 2, figsize=(12, 7.5), squeeze=False)
    for col in range(2):
        for row, (w, key, div, yl, _) in enumerate(panels[col]):
            a = ax[row][col]
            for k, system in enumerate(('Baseline', 'F2Load')):
                v = [mean([r[key] / div for r in data[lab, w][k] if r[key] is not None]) if (lab, w) in data else None
                     for _, lab in xs]
                a.bar([p + (k - 0.5) * 0.4 for p, _ in xs], [y or 0 for y in v], 0.4, label=system, **style(system))
            a.set_ylabel(yl); a.set_ylim(bottom=0)
            a.set_xticks([p for p, _ in xs]); a.set_xticklabels(ticks if row == 2 else [], rotation=90)
            if row == 0:   # parameter group names above the top panel
                top = a.secondary_xaxis('top')
                top.set_xticks([c for c, _ in centers]); top.set_xticklabels([n for _, n in centers])
                top.tick_params(length=0)
                a.set_title('(a) YCSB C' if col == 0 else '(b) YCSB A', pad=22)
            if row == 2:
                a.set_xlabel('Loading configuration')
            for (p0, _), (p1, _) in zip(xs, xs[1:]):   # a thin separator between groups
                if p1 - p0 > 1:
                    a.axvline((p0 + p1) / 2, color='grey', linewidth=0.5)
    save(fig, 'fig13', 'Figure 13: Fidelity under varying loading configurations')


def memory():
    rows = []
    for c, lab in (('1kb_1tb', '1 KB'), ('91b_1tb', '91 B')):
        for ex, el in (('f2load_', 'off'), ('f2load_exact_', 'on')):
            fs, _ = runs(f'{ex}{c}_r1')
            if fs:
                g = peak_rss_gb(fs[0])
                rows.append([lab, el, fmt(g, 2), fmt(100 * g * 1e9 / dataset_bytes(fs[0]), 3)])
    if not rows:
        print('\n== Memory ==\n  missing runs (run_memory.sh)'); return
    table('Memory (§5.5)', ['pairs', 'exact keys', 'peak RSS GB', '% of dataset'], rows)


def fig14():
    ds, src = runs('baseline_1kb_1tb_r*')
    base_gb = mean([sum(mb for _, mb in base_levels(d).values()) / 1024 for d in ds])
    rows, ks, tt, dev = [], [], [], []
    for k in (128, 256, 512, 1024, 2048):
        fs, _ = runs(f'f2load_kmv{k}_1kb_1tb_r*')
        if not fs:
            continue
        gb = sum(mb for _, mb in f2_levels(fs[0]).values()) / 1024
        ks.append(str(k)); tt.append(f2_elapsed(fs[0]) / 60); dev.append(100 * abs(gb / base_gb - 1))
        rows.append([k, fmt(tt[-1], 2), fmt(gb), fmt(dev[-1], 2)])
    if not rows:
        print('\n== Figure 14 ==\n  missing runs (run_fig14.sh)'); return
    table('Figure 14', ['KMV samples', 'load min', 'DB GB', 'size deviation %'], rows, src)
    fig, ax = figure(2)
    if fig is None:
        return
    bars(ax[0][0], ks, [('F2Load', tt, None)], 'Loading time (min)', '(a) Loading time')
    bars(ax[0][1], ks, [('F2Load', dev, None)], 'DB size deviation (%)', '(b) DB size deviation')
    for a in ax[0]:
        a.set_xlabel('KMV sample budget')
    save(fig, 'fig14', 'Figure 14: Sensitivity to KMV sample budget')


FIGS = dict(fig02=fig02, fig03=fig03, fig05=fig05, fig08=fig08, fig09=fig09, fig10=fig10, fig11=fig11,
            fig12=fig12, fig13=fig13, memory=memory, fig14=fig14)


def main():
    global R
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('figures', nargs='*', default=[])
    p.add_argument('--results', default=str(AE / 'results'))
    a = p.parse_args()
    R = Path(a.results)
    bad = [f for f in a.figures if f not in FIGS]
    if bad:
        p.error(f'unknown figure {bad}; choose from {list(FIGS)}')
    if plt is None:
        print('matplotlib is not installed: printing the tables only (see README, Requirements)')
    for name in a.figures or FIGS:
        try:
            FIGS[name]()
        except Exception as e:   # one figure's missing or partial runs should not stop the others
            print(f'\n== {name} ==\n  could not be drawn ({type(e).__name__}: {e})')
    if SAVED:
        print(f'\nFigures saved in {(R / "figures").resolve()}: {", ".join(SAVED)}')
    else:
        print('\nNo figure was drawn.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
