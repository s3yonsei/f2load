#!/usr/bin/env bash
# C2 (fidelity): F2Load loads of the 1 TB dataset (1 KB pairs), each followed by YCSB A-F on the
# loaded DB. fast27_ae/report.py compares the results with the YCSB runs on the baseline DBs in
# fast27_ae/baseline_logs.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_c2.sh
#
# Required:  DB_ROOT          directory on the device under test (about 1.1 TB free)
# Optional:  REPS (5)         number of loads
#            YCSB_SECONDS (300), CACHE_GIB (50), WORKLOADS (abcdef)
#            KEEP=1           keep each DB instead of deleting it after its YCSB runs
# Each rep writes fast27_ae/results/c2_1t_r<i> (load) and ycsb_c2_1t_r<i> (YCSB).
# Finished reps are skipped, so the script can be rerun after an interruption.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
REPS=${REPS:-5}
GIB=${GIB:-1000}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
. "$REPO/fast27_ae/lib/reps.sh"

for i in $(seq 1 "$REPS"); do
  id=c2_1t_r$i
  load_once "$id" EXACT_MEMBERSHIP=0
  ycsb_once "$id" "ycsb_$id" "${WORKLOADS:-abcdef}"
  drop_db "$id"
done
echo "[c2] done; run fast27_ae/report.py"
