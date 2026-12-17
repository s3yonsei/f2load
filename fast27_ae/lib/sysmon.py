#!/usr/bin/env python3
"""Basic measurements for every experiment run.

  sysmon.py run --out DIR [--dev DEV] [--evict PATH ...] -- CMD ARGS...

DEV is the block device name in /proc/diskstats (e.g. md0, nvme0n1). It defaults to $VCOMP_DEV,
else the device holding the first --evict path, else the one holding the current directory.
Before CMD: evicts the page cache of every file under each --evict path (posix_fadvise DONTNEED;
the global drop_caches needs root, which the runners do not assume). While CMD runs: samples the
block device (/proc/diskstats) and all CPUs (/proc/stat) every second into DIR/sysmon.tsv. After:
writes DIR/sysmon.json with elapsed time, disk read/write bytes and bandwidth, CPU utilization and
the cache-drop result. Exits with CMD's exit code; CMD's stdout/stderr are inherited.
Python callers use Monitor (context manager) or run()."""
import argparse, json, os, signal, subprocess, sys, threading, time
from pathlib import Path

SECTOR = 512


def disk(dev):
    with open('/proc/diskstats') as f:
        for line in f:
            p = line.split()
            if p[2] == dev:
                return int(p[5]) * SECTOR, int(p[9]) * SECTOR  # sectors read, sectors written
    raise SystemExit(f'sysmon: device {dev} not in /proc/diskstats')


def device_of(path):
    """Block device name in /proc/diskstats that holds path (walks up to an existing parent)."""
    path = Path(path).resolve()
    while not path.exists():
        path = path.parent
    st = os.stat(path)
    with open(f'/sys/dev/block/{os.major(st.st_dev)}:{os.minor(st.st_dev)}/uevent') as f:
        return next(l.split('=', 1)[1].strip() for l in f if l.startswith('DEVNAME='))


def default_dev(evict_paths=()):
    return os.environ.get('VCOMP_DEV') or device_of(next(iter(evict_paths), '.'))


def cpu():
    with open('/proc/stat') as f:
        v = list(map(int, f.readline().split()[1:]))
    user, nice, system, idle, iowait, irq, softirq, steal = (v + [0] * 8)[:8]
    return dict(user=user + nice, system=system + irq + softirq, iowait=iowait, idle=idle, steal=steal)


def cpu_pct(a, b):
    d = {k: b[k] - a[k] for k in a}
    tot = sum(d.values()) or 1
    return {k: 100 * v / tot for k, v in d.items()} | {'busy': 100 * (d['user'] + d['system']) / tot}


def evict(paths):
    """Drop the page cache of every file under paths; returns (files, bytes) evicted."""
    files = size = 0
    for root in paths:
        root = Path(root)
        it = [root] if root.is_file() else (p for p in root.rglob('*') if p.is_file()) if root.exists() else []
        for p in it:
            try:
                fd = os.open(p, os.O_RDONLY)
            except OSError:
                continue
            try:
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                files += 1; size += os.fstat(fd).st_size
            finally:
                os.close(fd)
    return files, size


class Monitor:
    """with Monitor(out, dev, evict_paths) as m: ...; set m.rc before leaving to record the exit code."""
    def __init__(self, out, dev=None, evict_paths=()):
        self.evict_paths, self.rc = list(evict_paths), None
        self.out, self.dev = Path(out), dev or default_dev(self.evict_paths)

    def __enter__(self):
        self.out.mkdir(parents=True, exist_ok=True)
        os.sync()
        self.ev = evict(self.evict_paths)
        self.stop, self.peak = threading.Event(), {'read': 0.0, 'write': 0.0}
        self.d0, self.c0, self.t0 = disk(self.dev), cpu(), time.time()
        self.th = threading.Thread(target=self._sample, daemon=True); self.th.start()
        return self

    def _sample(self):
        prev_d, prev_c, prev_t = self.d0, self.c0, self.t0
        with (self.out / 'sysmon.tsv').open('w') as f:
            f.write('t_sec\tread_MBps\twrite_MBps\tcpu_busy_pct\tcpu_user_pct\tcpu_sys_pct\tcpu_iowait_pct\n')
            while not self.stop.wait(1.0):
                d, c, t = disk(self.dev), cpu(), time.time()
                dt = t - prev_t
                r, w = (d[0] - prev_d[0]) / dt / 1e6, (d[1] - prev_d[1]) / dt / 1e6
                self.peak['read'], self.peak['write'] = max(self.peak['read'], r), max(self.peak['write'], w)
                p = cpu_pct(prev_c, c)
                f.write(f'{t - self.t0:.1f}\t{r:.1f}\t{w:.1f}\t{p["busy"]:.1f}\t{p["user"]:.1f}\t'
                        f'{p["system"]:.1f}\t{p["iowait"]:.1f}\n')
                f.flush()
                prev_d, prev_c, prev_t = d, c, t

    def __exit__(self, *exc):
        d1, c1, t1 = disk(self.dev), cpu(), time.time()
        self.stop.set(); self.th.join()
        el = t1 - self.t0
        rd, wr = d1[0] - self.d0[0], d1[1] - self.d0[1]
        self.result = dict(
            device=self.dev, elapsed_sec=el, exit_code=self.rc,
            disk_read_bytes=rd, disk_write_bytes=wr,
            disk_read_MBps_avg=rd / el / 1e6, disk_write_MBps_avg=wr / el / 1e6,
            disk_read_MBps_peak=self.peak['read'], disk_write_MBps_peak=self.peak['write'],
            cpu_pct_avg={k: round(v, 2) for k, v in cpu_pct(self.c0, c1).items()}, ncpu=os.cpu_count(),
            cache_drop=dict(method='posix_fadvise DONTNEED',
                            paths=[str(p) for p in self.evict_paths], files=self.ev[0], bytes=self.ev[1]),
            note='device counters include every process using the device')
        (self.out / 'sysmon.json').write_text(json.dumps(self.result, indent=1))
        return False


def run(argv, out, dev=None, evict_paths=()):
    with Monitor(out, dev, evict_paths) as m:
        proc = subprocess.Popen(argv)
        try:
            m.rc = proc.wait()
        except KeyboardInterrupt:
            proc.send_signal(signal.SIGINT); m.rc = proc.wait()
    return m.rc, m.result


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--out', required=True)
    r.add_argument('--dev', default=None)
    r.add_argument('--evict', action='append', default=[])
    r.add_argument('argv', nargs=argparse.REMAINDER)
    a = ap.parse_args()
    argv = a.argv[1:] if a.argv[:1] == ['--'] else a.argv
    rc, _ = run(argv, a.out, a.dev, a.evict)
    sys.exit(rc)


if __name__ == '__main__':
    main()
