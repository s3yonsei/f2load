#!/usr/bin/env bash
# Figure 12 (§5.3): exact key preservation. Five F2Load loads of 1 TB with 1 KB pairs and the mode on.
# Each DB's key set is compared with the keys fillrandom ingests (build/f2load_keyset_check), then
# YCSB C and MixGraph run for 300 s. The baseline comes from fast27_ae/baseline_logs, or from the
# BASELINE=run loads of run_fig10_11.sh.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig12.sh
#
# One repetition takes about 15 minutes and needs about 1.1 TB free. REPS (5) sets the number of loads.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

REPS=${REPS:-5}
steps "$REPS"
for i in $(seq 1 "$REPS"); do
  id=f2load_exact_1kb_1tb_r$i
  step $id
  if done_load $id && [ -s "$OUT/$id/keyset.txt" ] && ycsb_done $id f2load cm; then log "[$id] done earlier"; continue; fi
  NEED_DB=1 load f2load $id GIB="$(g 1000)" EXACT_MEMBERSHIP=1
  [ -s "$OUT/$id/keyset.txt" ] || "$REPO/build/f2load_keyset_check" --db "$DB_ROOT/$id/f2load" --num $(( $(g 1000) * 1073741824 / 1024 )) > "$OUT/$id/keyset.txt"
  ycsb $id f2load 1kb_1tb cm
  drop $id
done
log "Figure 12 done; run fast27_ae/plot.py fig12"
