#!/usr/bin/env bash
# Functional test (about 3 minutes): loads a small dataset with baseline RocksDB and with F2Load,
# runs YCSB C on both, and prints the comparison with PASS or FAIL.
#
#   DB_ROOT=/path/on/an/ssd ./functional_test.sh
#
# DB_ROOT needs about 3 x GIB of free space; everything this script writes goes under
# $DB_ROOT/ft_* and is deleted at the end (KEEP=1 keeps the DBs).
# Optional: GIB (10), THREADS (min(nproc, 32)), YCSB_SECONDS (60). Run ./build.sh first.
set -euo pipefail
# RocksDB keeps every SST of a 1 TB DB open (over 10,000 files), more than the usual soft limit
ulimit -n "$(ulimit -Hn)" 2>/dev/null || true

REPO=$(cd "$(dirname "$0")" && pwd)
export DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on an SSD}
GIB=${GIB:-10}
N=$(nproc); THREADS=${THREADS:-$(( N < 32 ? N : 32 ))}
YCSB_SECONDS=${YCSB_SECONDS:-60}
TAG=ft_$(date +%Y%m%d_%H%M%S)
OUT=$REPO/fast27_ae/results
for b in "$REPO/db_bench" "$REPO/build/rocksdb-10.10.1/db_bench" "$REPO/build/rocksdb-10.10.1-ycsb/db_bench"; do
  [ -x "$b" ] || { echo "missing $b; run ./build.sh first" >&2; exit 1; }
done
need=$(( 3 * GIB * 1073741824 ))
avail=$(df -B1 --output=avail "$DB_ROOT" | tail -1)
[ "$avail" -ge "$need" ] || { echo "$DB_ROOT has $((avail >> 30)) GiB free; need $((need >> 30)) GiB" >&2; exit 1; }
cleanup() { rm -rf "${DB_ROOT:?}/${TAG}_staging"; [ "${KEEP:-0}" = 1 ] || rm -rf "${DB_ROOT:?}/${TAG}_base" "${DB_ROOT:?}/${TAG}_f2"; }
trap cleanup EXIT

echo "[1/3] baseline RocksDB load, $GIB GiB of 1 KB pairs"
RUN_ID=${TAG}_base GIB=$GIB MAX_BG_JOBS=$THREADS "$REPO/fast27_ae/load_baseline.sh"
echo "[2/3] F2Load load, $GIB GiB of 1 KB pairs"
RUN_ID=${TAG}_f2 GIB=$GIB THREADS=$THREADS "$REPO/fast27_ae/load_f2load.sh"
echo "[3/3] YCSB C for ${YCSB_SECONDS}s on each DB"
python3 "$REPO/fast27_ae/run_ycsb.py" --run-id ${TAG}_ycsb --db-root "$DB_ROOT" --staging-root "$DB_ROOT/${TAG}_staging" \
  --dbs "${TAG}_base/baseline:$GIB,${TAG}_f2/f2load:$GIB" --workloads c \
  --duration "$YCSB_SECONDS" --cache-gib 1 --threads "$THREADS"

echo
if python3 "$REPO/fast27_ae/compare_loads.py" "$OUT/${TAG}_base" "$OUT/${TAG}_f2" "$OUT/${TAG}_ycsb"; then
  echo "PASS (logs: $OUT/${TAG}_*)"
else
  echo "FAIL (logs: $OUT/${TAG}_*)"; exit 1
fi
