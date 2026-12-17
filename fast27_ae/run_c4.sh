#!/usr/bin/env bash
# C4 (memory overhead): F2Load loads of the 1 TB dataset (1 KB pairs). fast27_ae/report.py reports
# F2Load's peak RSS during loading as a fraction of the dataset size. Each DB is deleted right after
# its load.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_c4.sh
#
# Required:  DB_ROOT          directory on the device under test (about 1.1 TB free)
# Optional:  REPS (1), GIB (1000), KEEP=1 keeps the DBs
# Each load writes fast27_ae/results/mem_1t_r<i>. Finished loads are skipped.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
REPS=${REPS:-1}
GIB=${GIB:-1000}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
. "$REPO/fast27_ae/lib/reps.sh"

for i in $(seq 1 "$REPS"); do
  id=mem_1t_r$i
  load_once "$id" EXACT_MEMBERSHIP=0
  drop_db "$id"
done
echo "[c4] done; run fast27_ae/report.py"
