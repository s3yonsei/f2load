#!/usr/bin/env bash
# Figure 13 (§5.4): fidelity under other loading configurations. Starting from 1 TB of 1 KB pairs,
# one parameter changes at a time: 91 B and 10 KB pairs, 2/4/8 TB, 25/50/100% key uniqueness, lz4,
# and level sizes 256 MB x 4 and 1024 MB x 10. Each is loaded with F2Load (exact key preservation on)
# and measured with YCSB C and A for 300 s. The baseline comes from fast27_ae/baseline_logs;
# BASELINE=run loads and measures it the same way. The 1 TB reference (1kb_1tb) is measured too,
# and shares its run with run_fig12.sh.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig13.sh
#
# One repetition of every configuration takes about 4 hours (BASELINE=run about 30 hours) and needs
# about 7 TB free. REPS (1; the paper uses 5) and CFGS narrow it down.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

REPS=${REPS:-1} CFGS=${CFGS:-1kb_1tb 91b_1tb 10kb_1tb 1kb_2tb 1kb_4tb 1kb_8tb 1kb_1tb_uniq25 1kb_1tb_uniq50 1kb_1tb_uniq100 1kb_1tb_lz4 1kb_1tb_l1-256mb-x4 1kb_1tb_l1-1gb}
steps $(( REPS * $(wc -w <<< "$CFGS") * $([ "$BASELINE" = run ] && echo 2 || echo 1) ))
for i in $(seq 1 "$REPS"); do
  for c in $CFGS; do
    step f2load_exact_${c}_r$i; measure f2load f2load_exact_${c}_r$i $c ca EXACT_MEMBERSHIP=1
    [ "$BASELINE" = run ] && step baseline_${c}_r$i && measure baseline baseline_${c}_r$i $c ca
  done
done
log "Figure 13 done; run fast27_ae/plot.py fig13"
