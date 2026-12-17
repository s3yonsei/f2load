#!/usr/bin/env bash
# C3 (exact key preservation): F2Load loads of the 1 TB dataset with exact key preservation on.
# Each load is followed by
#   - a key-set check against the keys fillrandom ingests (build/f2load_keyset_check), and
#   - YCSB C, whose positive lookup rate fast27_ae/report.py compares with the baseline logs.
#
#   DB_ROOT=/path/on/the/ssd fast27_ae/run_c3.sh
#
# Required:  DB_ROOT          directory on the device under test (about 1.1 TB free)
# Optional:  REPS (5), GIB (1000), YCSB_SECONDS (300), CACHE_GIB (50), KEEP=1 keeps the DBs
# Each rep writes fast27_ae/results/exact_1t_r<i> (load and keyset.txt) and ycsb_exact_1t_r<i>.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
REPS=${REPS:-5}
GIB=${GIB:-1000}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
CHECK=$REPO/build/f2load_keyset_check
[ -x "$CHECK" ] || { echo "$CHECK is missing; run ./build.sh" >&2; exit 1; }
. "$REPO/fast27_ae/lib/reps.sh"

for i in $(seq 1 "$REPS"); do
  id=exact_1t_r$i
  load_once "$id" EXACT_MEMBERSHIP=1
  if [ ! -s "$OUT/$id/keyset.txt" ]; then
    echo "[$id] checking the key set"
    "$CHECK" --db "$DB_ROOT/$id/f2load" --num "$(( GIB * 1073741824 / 1024 ))" > "$OUT/$id/keyset.tmp"
    mv "$OUT/$id/keyset.tmp" "$OUT/$id/keyset.txt"
  fi
  cat "$OUT/$id/keyset.txt"
  ycsb_once "$id" "ycsb_$id" c
  drop_db "$id"
done
echo "[c3] done; run fast27_ae/report.py"
