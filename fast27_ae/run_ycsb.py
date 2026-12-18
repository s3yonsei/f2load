#!/usr/bin/env python3
"""Run YCSB workloads A-F and MixGraph (letter m) on loaded DBs and record throughput, latency and RocksDB counters.

  fast27_ae/run_ycsb.py --run-id ycsb_100gb --db-root /path/on/the/ssd \
      --dbs baseline_100gb/baseline:100,f2load_100gb/f2load:100 --workloads ac --duration 300 --cache-gib 5

Each (DB, workload) cell runs on a staged copy (SSTs hard-linked, see lib/dbutil.stage_db), so the
loaded DB is never modified; the copy is removed when the cell finishes. Results go to
<out-root>/<run-id>/<db>__<workload>/result.json; cells that already have one are skipped.
Both loaders' DBs must be read with the same binary (the YCSB build from build.sh).
"""
import argparse, datetime, hashlib, json, os, re, resource, shutil, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'fast27_ae/lib'))
import sysmon  # noqa: E402  disk bandwidth / CPU / elapsed time per cell (sysmon.json, sysmon.tsv)
from dbutil import BASE, command, stage_db, deep_copy_db   # noqa: E402

BINARY = Path(os.environ.get('VCOMP_YCSB_BINARY', REPO / 'build' / 'rocksdb-10.10.1-ycsb' / 'db_bench'))
GIB = 1024 ** 3


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for c in iter(lambda: f.read(8 << 20), b''):
            h.update(c)
    return h.hexdigest()


def counters(text):
    c = {m.group(1): int(m.group(2))
         for m in re.finditer(r'^(rocksdb\.[\w.]+) COUNT : (\d+)', text, re.M)}
    for m in re.finditer(r'^(rocksdb\.[\w.]+) P50 : [\d.]+.*?COUNT : (\d+) SUM : (\d+)',
                         text, re.M):
        c[m.group(1) + '.count'] = int(m.group(2))
    return c


# VCOMP_YCSB_OVERRIDES="bloom_bits=5,compaction_pri=0": db_bench options to change for every cell
OVERRIDES = dict(kv.split('=', 1) for kv in os.environ.get('VCOMP_YCSB_OVERRIDES', '').split(',') if kv)


def options(db, log, workload, duration, cache, num, key, value, dist):
    return dict(_options(db, log, workload, duration, cache, num, key, value, dist), **OVERRIDES)


# MixGraph with the published ZippyDB fit (Cao et al., FAST '20). key_dist_a/b make it "prefix dist";
# without them db_bench falls back to uniform keys. MixGraph writes, so the run is followed by a
# compaction drain and the second stats dump is the one the metrics are read from.
MIXGRAPH = dict(keyrange_dist_a=14.18, keyrange_dist_b=-2.917, keyrange_dist_c=0.0164,
                keyrange_dist_d=-0.08082, keyrange_num=30,
                key_dist_a=0.002312, key_dist_b=0.3467, value_k=0.2615,
                value_sigma=25.45, iter_k=2.517, iter_sigma=14.236, mix_get_ratio=0.83,
                mix_put_ratio=0.14, mix_seek_ratio=0.03, mix_max_value_size=1024,
                sine_mix_rate=False)


def _options(db, log, workload, duration, cache, num, key, value, dist):
    if workload == 'mixgraph':
        o = _options(db, log, 'workloadc', duration, cache, num, key, value, dist)
        for k in [k for k in o if k.startswith('ycsb_')]:
            del o[k]
        o.update(MIXGRAPH, benchmarks='mixgraph,stats,waitforcompaction,stats,levelstats')
        return o
    bench = workload + (',waitforcompaction' if FIXED_OPS else '') + ',stats,levelstats'
    return dict(BASE, num=num, key_size=key, value_size=value, db=str(db),
                benchmarks=bench,
                use_existing_db=True, readonly=False,
                disable_auto_compactions=False, memtablerep='skip_list',
                threads=THREADS, duration=(0 if FIXED_OPS else duration),
                # fixed work: --reads is the per-thread op count, so the threads together run FIXED_OPS
                reads=((FIXED_OPS + THREADS - 1) // THREADS if FIXED_OPS else 10000000000),
                seed=87654321, ops_between_duration_checks=1,
                cache_type='lru_cache', cache_size=cache,
                cache_index_and_filter_blocks=True,
                pin_l0_filter_and_index_blocks_in_cache=False,
                pin_top_level_index_and_filter=False,
                open_files=-1, stats_level=3, histogram=True, perf_level=3,
                report_interval_seconds=1, report_file=str(log / 'report.rep'),
                stats_interval_seconds=30, stats_per_interval=1,
                ycsb_requestdistribution=dist or
                ('latest' if workload == 'workloadd' else 'zipfian'),
                ycsb_minscanlength=1, ycsb_maxscanlength=100,
                ycsb_scanlengthdistribution='uniform')


COPY_MODE = 'hardlink'
FIXED_OPS = 0
THREADS = 32


def run_cell(src, staging, out, workload, duration, cache, num, key, value, dist):
    out.mkdir(parents=True, exist_ok=True)
    if staging.exists():
        shutil.rmtree(staging)
    copy_secs = None
    if COPY_MODE == 'deep':
        identity, copy_secs = deep_copy_db(src, staging)
    else:
        identity = stage_db(src, staging)
    argv = command(BINARY, options(staging, out, workload, duration, cache,
                                     num, key, value, dist))
    (out / 'argv.json').write_text(json.dumps(argv, indent=1))
    start = time.time()
    # Poll stdout to record when the workload and the compaction drain end
    # (db_bench's inline waitforcompaction reports no time of its own).
    marks = {}
    mon = sysmon.Monitor(out, evict_paths=[staging])
    with mon, (out / 'stdout_stderr.log').open('wb') as f:
        proc = subprocess.Popen(argv, stdout=f, stderr=subprocess.STDOUT)
        seen = 0
        while True:
            rc = proc.poll()
            try:
                data = (out / 'stdout_stderr.log').read_bytes()
            except OSError:
                data = b''
            if len(data) > seen:
                chunk = data[seen:].decode(errors='replace'); seen = len(data)
                if 'run_end' not in marks and re.search(workload + r'\s*:\s*[\d.]+\s*micros/op', chunk):
                    marks['run_end'] = time.time()
                if 'drain_end' not in marks and 'waitforcompaction(' in chunk and 'finished' in chunk:
                    marks['drain_end'] = time.time()
            if rc is not None:
                mon.rc = rc
                break
            time.sleep(0.2)
    # keep the staged DB's RocksDB LOG (compaction timeline)
    try:
        shutil.copy2(str(staging / 'LOG'), str(out / 'LOG'))
    except OSError:
        pass
    text = (out / 'stdout_stderr.log').read_text(errors='replace')
    c = counters(text)
    m = re.search(workload + r'\s*:\s*([\d.]+)\s*micros/op\s*(\d+)\s*ops/sec', text)
    m_run = re.search(workload + r'\s*:\s*[\d.]+\s*micros/op\s*\d+\s*ops/sec\s*([\d.]+)\s*seconds\s*(\d+)\s*operations', text)
    m_drain = re.search(r'waitforcompaction\s*:\s*[\d.]+\s*micros/op\s*\d+\s*ops/sec\s*([\d.]+)\s*seconds', text)
    run_s = float(m_run.group(1)) if m_run else None
    ops_total = int(m_run.group(2)) if m_run else None
    drain_s = float(m_drain.group(1)) if m_drain else None
    if drain_s is None and 'run_end' in marks and 'drain_end' in marks:
        drain_s = round(marks['drain_end'] - marks['run_end'], 1)   # from the 0.2 s polling
    total_s = (run_s + drain_s) if (run_s is not None and drain_s is not None) else run_s
    pct = re.search(r'Percentiles:\s*P50:\s*([\d.]+)\s*P75:\s*([\d.]+)\s*'
                    r'P99:\s*([\d.]+)\s*P99\.9:\s*([\d.]+)', text)
    reads = c.get('rocksdb.number.keys.read', 0)
    probes = (c.get('rocksdb.bloom.filter.useful', 0) +
              c.get('rocksdb.bloom.filter.full.positive', 0))
    # positive lookup: Gets that found the key at any level / all Gets
    # (number.keys.read counts Get calls, found or not)
    found_keys = sum(c.get('rocksdb.' + k, 0)
                     for k in ('memtable.hit', 'l0.hit', 'l1.hit', 'l2andup.hit'))
    gets = c.get('rocksdb.number.keys.read', 0)

    res = dict(source=str(src), copy_mode=COPY_MODE, copy_seconds=copy_secs,
               fixed_ops=FIXED_OPS or None, ops_total=ops_total, run_seconds=run_s, drain_seconds=drain_s,
               total_seconds_incl_drain=total_s,
               ops_per_sec_incl_drain=(ops_total / total_s if (ops_total and total_s) else None), found_keys=found_keys, gets=gets,
               positive_lookup_pct=(100.0 * found_keys / gets if gets else None), workload=workload, distribution=dist, exit_code=rc,
               elapsed_sec=time.time() - start, cache_bytes=cache, num_keys=num,
               finished_at=now(),
               ops_per_sec=int(m.group(2)) if m else None,
               micros_per_op=float(m.group(1)) if m else None,
               p50_us=float(pct.group(1)) if pct else None,
               p99_us=float(pct.group(3)) if pct else None,
               p999_us=float(pct.group(4)) if pct else None,
               keys_read=reads, keys_written=c.get('rocksdb.number.keys.written', 0),
               filter_probes=probes,
               filter_probes_per_read=probes / reads if reads else None,
               bloom_full_positive=c.get('rocksdb.bloom.filter.full.positive', 0),
               bloom_true_positive=c.get('rocksdb.bloom.filter.full.true.positive', 0),
               compact_write_bytes=c.get('rocksdb.compact.write.bytes', 0),
               compact_read_bytes=c.get('rocksdb.compact.read.bytes', 0),
               flush_write_bytes=c.get('rocksdb.flush.write.bytes', 0),
               bytes_read=c.get('rocksdb.bytes.read', 0),
               bytes_written=c.get('rocksdb.bytes.written', 0),
               sst_read_count=c.get('rocksdb.sst.read.micros.count', 0),
               source_identity_ssts=len(identity.get('ssts', [])))
    res['sysmon'] = mon.result
    (out / 'result.json').write_text(json.dumps(res, indent=1))
    shutil.rmtree(staging, ignore_errors=True)     # removes only the staged copy
    return res


def main():
    # RocksDB keeps every SST of a 1 TB DB open (over 10,000 files), more than the usual soft limit
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (hard, hard))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--run-id', required=True)
    p.add_argument('--db-root', required=True, help='directory holding the loaded DBs')
    p.add_argument('--staging-root', default=None, help='where the per-cell copies go (default <db-root>/ycsb_staging)')
    p.add_argument('--out-root', default=str(REPO / 'fast27_ae' / 'results'))
    p.add_argument('--dbs', required=True,
                   help='comma-separated DB:GiB[:key:value], DB relative to --db-root (key/value default 24/1000)')
    p.add_argument('--workloads', default='abcdef', help='YCSB workload letters; m is MixGraph')
    p.add_argument('--duration', type=int, default=300, help='seconds per cell')
    p.add_argument('--cache-gib', type=int, default=50, help='block cache size')
    p.add_argument('--distribution', default=None, help='request distribution (default zipfian; latest for D)')
    p.add_argument('--fixed-ops', type=int, default=0,
                   help='run a fixed number of operations instead of --duration, then wait for compaction')
    p.add_argument('--threads', type=int, default=32, help='client threads')
    p.add_argument('--copy-mode', default='hardlink', choices=['hardlink', 'deep'],
                   help='deep: copy the SSTs instead of hard-linking them')
    a = p.parse_args()
    global COPY_MODE, FIXED_OPS, THREADS
    COPY_MODE = a.copy_mode; FIXED_OPS = a.fixed_ops; THREADS = a.threads
    staging_root = Path(a.staging_root or Path(a.db_root) / 'ycsb_staging')
    root = Path(a.out_root) / a.run_id
    root.mkdir(parents=True, exist_ok=True)
    (root / 'manifest.json').write_text(json.dumps(dict(
        created=now(), binary=str(BINARY), binary_sha256=sha(BINARY),
        workloads=a.workloads, duration=a.duration, cache_gib=a.cache_gib, fixed_ops=a.fixed_ops,
        copy_mode=a.copy_mode, threads=a.threads, base_options=BASE), indent=2, default=str))
    results = []
    for spec in a.dbs.split(','):
        parts = spec.split(':')
        name = parts[0]
        key = int(parts[2]) if len(parts) > 2 and parts[2] else 24
        value = int(parts[3]) if len(parts) > 3 and parts[3] else 1000
        num = int(parts[1]) * GIB // (key + value) if len(parts) > 1 and parts[1] else 1000 * GIB // (key + value)
        src = Path(a.db_root) / name
        if not src.exists():
            print(f'  missing: {src}', flush=True); continue
        for letter in a.workloads:
            workload = 'mixgraph' if letter == 'm' else 'workload' + letter
            out = root / f'{name}__{workload}'
            if (out / 'result.json').exists():
                results.append(json.loads((out / 'result.json').read_text()))
                print(f'  skipped (done): {name} {workload}', flush=True); continue
            print(f'[{now()}] {name} {workload} start', flush=True)
            r = run_cell(src, staging_root / f'{name}__{workload}', out,
                         workload, a.duration, a.cache_gib * GIB, num, key, value,
                         a.distribution)
            print(f'[{now()}] {name} {workload}: {r["ops_per_sec"]} ops/s, '
                  f'compaction write {r["compact_write_bytes"]/1e9:.1f} GB', flush=True)
            results.append(r)
            (root / 'results.json').write_text(json.dumps(results, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
