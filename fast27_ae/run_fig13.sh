#!/usr/bin/env bash
# Figure 13 (§5.4): fidelity under other loading configurations. Starting from 1 TB of 1 KB pairs,
# one parameter changes at a time: 91 B and 10 KB pairs, 2/4/8 TB, 25/50/100% key uniqueness, lz4,
# and level sizes 256 MB x 4 and 1024 MB x 10. Each is loaded with F2Load (exact key preservation on)
# and measured with YCSB C and A for 300 s. The baseline comes from fast27_ae/baseline_logs;
# BASELINE=run loads and measures it the same way. The 1 TB reference is run_fig12.sh.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig13.sh
#
# One repetition of every configuration takes about 4 hours (BASELINE=run about 30 hours) and needs
# about 7 TB free. REPS (1; the paper uses 5) and CFGS narrow it down.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

for i in $(seq 1 "${REPS:-1}"); do
  for c in ${CFGS:-91_1t 10k_1t 1k_2t 1k_4t 1k_8t u25 u50 u100 lz4_1k 256m4 1024m10}; do
    measure f2load f2x_${c}_r$i $c ca EXACT_MEMBERSHIP=1
    [ "$BASELINE" = run ] && measure baseline base_${c}_r$i $c ca
  done
done
log "Figure 13 done; run fast27_ae/plot.py fig13"
