#!/usr/bin/env bash
# Figure 5 (§3.2): YCSB C on baseline DBs loaded with different configurations (4 TB, lz4, a level
# size multiplier of 4, 25% key uniqueness, and the 1 TB reference). Only the baseline is measured,
# so by default the figure is drawn from fast27_ae/baseline_logs and nothing runs.
#
#   BASELINE=run DB_ROOT=/path/on/the/ssd fast27_ae/run_fig05.sh
#
# BASELINE=run takes about 12 hours and needs about 4.5 TB free.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

[ "$BASELINE" = run ] || { log "Figure 5 measures only the baseline and is drawn from the baseline logs; BASELINE=run loads it"; exit 0; }
for c in 1k_1t 1k_4t lz4_1k 256m4 u25; do measure baseline base_${c}_r1 $c c; done
log "Figure 5 done; run fast27_ae/plot.py fig05"
