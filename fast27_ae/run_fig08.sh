#!/usr/bin/env bash
# Figure 8 (§5.2): loading time from 500 GB to 8 TB with 1 KB and 91 B pairs. Each load also prints the
# bytes it wrote to disk (the disk write reduction of §5.2). F2Load loads every point and deletes each
# DB right after. The baseline comes from fast27_ae/baseline_logs, or BASELINE=run loads it too (the
# same loads as run_fig02.sh) and keeps its DBs. The 91 B 8 TB baseline would take over a day, so it
# is never loaded and plot.py projects it from 2 TB and 4 TB.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig08.sh
#
# About 3 hours and 7 TB free (BASELINE=run about 2 days). SIZES ("500gb 1tb 2tb 4tb 8tb") and KV
# ("1kb 91b") narrow it down.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

# writes_line ID: loading time and the bytes written to disk by one load
writes_line() {
  python3 - "$OUT/$1" <<'PY'
import json, re, sys
from pathlib import Path
d = Path(sys.argv[1]); m = (d / 'manifest.txt').read_text()
if (d / 'phase1').is_dir():   # F2Load: device writes of both phases, loading time = phase 1
    gb = sum(json.loads((d / p / 'sysmon.json').read_text()).get('disk_write_bytes', 0) for p in ('phase1', 'phase2')) / 1e9
    sec = float(re.findall(r'^phase1_elapsed_sec=([\d.]+)', m, re.M)[-1])
else:                         # baseline: bytes its flushes and compactions wrote
    t = (d / 'stdout_stderr.log').read_text(errors='replace')
    gb = float(re.findall(r'Cumulative compaction: ([\d.]+) GB write', t)[-1]) + float(re.findall(r'Flush\(GB\): cumulative ([\d.]+)', t)[-1])
    sec = float(re.findall(r'^elapsed_sec=([\d.]+)', m, re.M)[-1])
print(f'[{d.name}] loading time {sec:,.0f} s, disk writes {gb:,.1f} GB')
PY
}

KV=${KV:-1kb 91b} SIZES=${SIZES:-500gb 1tb 2tb 4tb 8tb}
steps $(( $(wc -w <<< "$KV") * $(wc -w <<< "$SIZES") * $([ "$BASELINE" = run ] && echo 2 || echo 1)
  - $([ "$BASELINE" = run ] && echo 1 || echo 0) * $(grep -c 91b <<< "$KV") * $(grep -c 8tb <<< "$SIZES") ))
for kv in $KV; do
  for s in $SIZES; do
    step f2load_${kv}_${s}_r1; f2 f2load_${kv}_${s}_r1 ${kv}_$s; writes_line f2load_${kv}_${s}_r1
    if [ "$BASELINE" = run ] && [ "${kv}_$s" != 91b_8tb ]; then step baseline_${kv}_${s}_r1; base baseline_${kv}_${s}_r1 ${kv}_$s; writes_line baseline_${kv}_${s}_r1; fi
  done
done
log "Figure 8 done; run fast27_ae/plot.py fig08"
