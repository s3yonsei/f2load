#!/usr/bin/env bash
# C1 (loading speed): F2Load loads of 1 TB, 2 TB and 4 TB (1 KB pairs). fast27_ae/report.py compares
# their loading times with the baseline loads in fast27_ae/baseline_logs. Each DB is deleted right
# after its load.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_c1.sh
#
# Required:  DB_ROOT          directory on the device under test (about 4.5 TB free)
# Optional:  SIZES ("1000 2000 4000")  dataset sizes in GiB; REPS (1) loads per size; KEEP=1 keeps the DBs
# Each load writes fast27_ae/results/f2_<size/1000>t_r<i>. Finished loads are skipped.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
REPS=${REPS:-1}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
. "$REPO/fast27_ae/lib/reps.sh"

for GIB in ${SIZES:-1000 2000 4000}; do
  for i in $(seq 1 "$REPS"); do
    id=f2_$(( GIB / 1000 ))t_r$i
    load_once "$id" EXACT_MEMBERSHIP=0
    drop_db "$id"
  done
done
echo "[c1] done; run fast27_ae/report.py"
