#!/usr/bin/env bash
# §5.5 (no figure): F2Load's peak memory during loading, at 1 TB with 1 KB and 91 B pairs, with exact
# key preservation off and on. Only F2Load is measured. The loads are the same runs as those of
# run_fig08.sh and run_fig12.sh, so finished ones are not repeated.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_memory.sh
#
# About 20 minutes; needs about 1.1 TB free.
REPO=$(cd "$(dirname "$0")/.." && pwd)
. "$REPO/fast27_ae/lib/exp.sh"

steps 4
for c in 1kb_1tb 91b_1tb; do
  step f2load_${c}_r1; f2 f2load_${c}_r1 $c
  step f2load_exact_${c}_r1; f2 f2load_exact_${c}_r1 $c EXACT_MEMBERSHIP=1
done
log "Memory done; run fast27_ae/plot.py memory"
