#!/usr/bin/env bash
# Figures 10 and 11 (§5.3): five F2Load loads of 1 TB with 1 KB pairs. Figure 10 compares the final
# LSM-tree (per-level size and SST count); Figure 11 runs YCSB A-F and MixGraph on each DB for 300 s
# (throughput, positive lookups, filter checks per lookup, compaction writes). The baseline comes from
# fast27_ae/baseline_logs; BASELINE=run loads and measures five baseline DBs the same way.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig10_11.sh
#
# One repetition takes about 45 minutes (baseline about 2 hours) and needs about 1.1 TB free.
# REPS (5) sets the number of loads.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

REPS=${REPS:-5}
steps $(( REPS * $([ "$BASELINE" = run ] && echo 2 || echo 1) ))
for i in $(seq 1 "$REPS"); do
  step f2load_1kb_1tb_r$i; measure f2load f2load_1kb_1tb_r$i 1kb_1tb abcdefm
  [ "$BASELINE" = run ] && step baseline_1kb_1tb_r$i && measure baseline baseline_1kb_1tb_r$i 1kb_1tb abcdefm
done
log "Figures 10 and 11 done; run fast27_ae/plot.py fig10 fig11"
