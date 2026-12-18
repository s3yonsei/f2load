#!/usr/bin/env bash
# Figure 3 (§3.1): loading alternatives at 1 TB with 1 KB pairs. Flush-only (compaction disabled) and
# fillseq (fillrandom's unique keys, once each, in sorted order) are loaded and measured with YCSB C
# (300 s) and YCSB A with 100 GiB of updates followed by a compaction drain. The baseline is the 1 TB
# reference of Figures 10 and 11: fast27_ae/baseline_logs, or the BASELINE=run runs of run_fig10_11.sh.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig03.sh
#
# About 3 hours; needs about 1.2 TB free.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

alt() { # ID VAR=value...
  local id=$1; shift
  step "$id"
  if done_load "$id" && ycsb_done "$id" baseline ca; then log "[$id] done earlier"; return; fi
  NEED_DB=1 load baseline "$id" GIB="$(g 1000)" "$@"
  ycsb "$id" baseline 1kb_1tb c
  ycsb "$id" baseline 1kb_1tb a --fixed-ops $(( 209715200 * SCALE_PCT / 100 ))
  drop "$id"
}
steps 2
alt flushonly_1kb_1tb_r1 MODE=flushonly
alt fillseq_1kb_1tb_r1 MODE=trace TRACE="$(fillseq_trace)"
log "Figure 3 done; run fast27_ae/plot.py fig03"
