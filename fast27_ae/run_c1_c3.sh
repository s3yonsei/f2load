#!/usr/bin/env bash
# C1-C3: F2Load loads of the 1 TB dataset (1 KB pairs), each followed by YCSB A-F on the loaded DB.
# The baseline side comes from fast27_ae/baseline_logs (five loads and their YCSB runs on the same
# machine); fast27_ae/report.py compares the two.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_c1_c3.sh
#
# Required:  DB_ROOT          directory on the device under test (about 1.1 TB free)
# Optional:  REPS (5)         number of loads
#            GIB (1000)       dataset size
#            YCSB_SECONDS (300), CACHE_GIB (50), WORKLOADS (abcdef)
#            KEEP=1           keep each DB instead of deleting it after its YCSB runs
# Each rep writes fast27_ae/results/f2_1t_r<i> (load) and fast27_ae/results/ycsb_f2_1t_r<i> (YCSB).
# Finished reps are skipped, so the script can be rerun after an interruption.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
REPS=${REPS:-5}
GIB=${GIB:-1000}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
. "$REPO/fast27_ae/lib/reps.sh"

for i in $(seq 1 "$REPS"); do
  id=f2_1t_r$i
  load_once "$id" EXACT_MEMBERSHIP=0
  ycsb_once "$id" "ycsb_$id" "${WORKLOADS:-abcdef}"
  drop_db "$id"
done
echo "[c1-c3] done; run fast27_ae/report.py"
