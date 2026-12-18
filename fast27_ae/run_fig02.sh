#!/usr/bin/env bash
# Figure 2 (§2.2): baseline loading cost. (a) loading time by dataset size, (b) by KV size and
# compression, (c) compaction time by stage. Only the baseline is measured, so by default the figure
# is drawn from fast27_ae/baseline_logs and nothing runs.
#
#   BASELINE=run DB_ROOT=/path/on/the/ssd fast27_ae/run_fig02.sh
#
# BASELINE=run loads the baseline at 500 GB to 8 TB with 1 KB and 91 B pairs (shared with
# run_fig08.sh), at 1 TB with lz4, and four 1 TB loads with the stage timers for (c). It takes about
# 4 days and needs about 9 TB free. SIZES ("0.5t 1t 2t 4t 8t") and KV ("1k 91") narrow it down.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

[ "$BASELINE" = run ] || { log "Figure 2 measures only the baseline and is drawn from the baseline logs; BASELINE=run loads it"; exit 0; }
for kv in ${KV:-1k 91}; do
  for s in ${SIZES:-0.5t 1t 2t 4t 8t}; do base base_${kv}_${s}_r1 ${kv}_$s; done
done
base base_lz4_1k_r1 lz4_1k
base base_lz4_91_r1 lz4_91
for c in 1k_1t lz4_1k 91_1t lz4_91; do base prof_${c}_r1 $c PROFILE=1; done
log "Figure 2 done; run fast27_ae/plot.py fig02"
