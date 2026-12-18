#!/usr/bin/env bash
# Figure 2 (§2.2): baseline loading cost. (a) loading time by dataset size, (b) by KV size and
# compression, (c) compaction time by stage. Only the baseline is measured, so by default the figure
# is drawn from fast27_ae/baseline_logs and nothing runs.
#
#   BASELINE=run DB_ROOT=/path/on/the/ssd fast27_ae/run_fig02.sh
#
# BASELINE=run loads the baseline at 500 GB to 8 TB with 1 KB and 91 B pairs (shared with
# run_fig08.sh), at 1 TB with lz4, and four 1 TB loads with the stage timers for (c). The 91 B 8 TB
# load would take over a day, so it is not run and plot.py projects it from 2 TB and 4 TB. It takes
# about 2.5 days and needs about 9 TB free. SIZES ("500gb 1tb 2tb 4tb 8tb") and KV ("1kb 91b") narrow it down.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

[ "$BASELINE" = run ] || { log "Figure 2 measures only the baseline and is drawn from the baseline logs; BASELINE=run loads it"; exit 0; }
KV=${KV:-1kb 91b} SIZES=${SIZES:-500gb 1tb 2tb 4tb 8tb}
steps $(( $(wc -w <<< "$KV") * $(wc -w <<< "$SIZES") + 6 - ($(grep -c 91b <<< "$KV") * $(grep -c 8tb <<< "$SIZES")) ))
for kv in $KV; do
  for s in $SIZES; do
    [ "${kv}_$s" = 91b_8tb ] && { log "baseline_91b_8tb_r1 is not loaded; plot.py projects it"; continue; }
    step baseline_${kv}_${s}_r1; base baseline_${kv}_${s}_r1 ${kv}_$s
  done
done
step baseline_1kb_1tb_lz4_r1; base baseline_1kb_1tb_lz4_r1 1kb_1tb_lz4
step baseline_91b_1tb_lz4_r1; base baseline_91b_1tb_lz4_r1 91b_1tb_lz4
for c in 1kb_1tb 1kb_1tb_lz4 91b_1tb 91b_1tb_lz4; do step baseline_profile_${c}_r1; base baseline_profile_${c}_r1 $c PROFILE=1; done
log "Figure 2 done; run fast27_ae/plot.py fig02"
