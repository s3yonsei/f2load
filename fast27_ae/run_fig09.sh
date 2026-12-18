#!/usr/bin/env bash
# Figure 9 (§5.2): average time of a flush and a compaction in the baseline against F2Load's vSST
# registration and virtual compaction, at 1 TB with 1 KB pairs. F2Load is loaded with its stage
# timers on. The baseline's stage times come from fast27_ae/baseline_logs; BASELINE=run loads it with
# the stage-timer build (build/rocksdb-10.10.1-profile, shared with run_fig02.sh).
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig09.sh
#
# About 5 minutes (BASELINE=run about 1.2 hours); needs about 1.1 TB free.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

f2 f2timing_1k_1t_r1 1k_1t P1_EXTRA="--vcomp_log_apply_timing=true --vcomp_sort_detail_timing=true"
[ "$BASELINE" = run ] && base prof_1k_1t_r1 1k_1t PROFILE=1
log "Figure 9 done; run fast27_ae/plot.py fig09"
