#!/usr/bin/env bash
# Figure 14 (§5.6): KMV sample budget. F2Load loads 1 TB of 1 KB pairs with 128 to 2048 samples and
# reports the loading time and how far the final DB size is from the baseline's. The baseline DB size
# comes from fast27_ae/baseline_logs, or from the BASELINE=run loads of run_fig10_11.sh.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_fig14.sh
#
# About 40 minutes; needs about 1.1 TB free.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

KMV=${KMV:-128 256 512 1024 2048}
steps $(wc -w <<< "$KMV")
for k in $KMV; do step f2load_kmv${k}_1kb_1tb_r1; f2 f2load_kmv${k}_1kb_1tb_r1 1kb_1tb KMV_SAMPLES=$k; done
log "Figure 14 done; run fast27_ae/plot.py fig14"
