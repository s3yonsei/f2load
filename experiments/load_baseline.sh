#!/usr/bin/env bash
# Baseline load: stock RocksDB 10.10.1 db_bench fillrandom, then flush and wait until no compaction is pending.
#
#   DB_ROOT=/path/on/the/ssd RUN_ID=base_100g GIB=100 experiments/load_baseline.sh
#
# Required:  DB_ROOT     directory on the device under test; the DB goes to $DB_ROOT/$RUN_ID/baseline
#            RUN_ID      name of this run
# Optional:  GIB (1000)  dataset size in GiB; KEY_SIZE (24) / VALUE_SIZE (1000) give the 1 KB pairs,
#                        48 / 43 the 91 B pairs
#            MAX_BG_JOBS (48), COMPRESSION (none), BLOOM_BITS (10), COMPACTION_PRI (3),
#            LEVEL_BASE (268435456), LEVEL_MULT (10)
#            BIN         db_bench to use (default: the stock build from build.sh)
#            OUT_ROOT    where logs go (default experiments/results); this run writes $OUT_ROOT/$RUN_ID
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
RUN_ID=${RUN_ID:?set RUN_ID}
MAX_BG_JOBS=${MAX_BG_JOBS:-48}
BIN=${BIN:-$REPO/build/rocksdb-10.10.1/db_bench}
# Every experiment uses RocksDB 10.10.1.
require_10101() { local v; v=$("$1" --version 2>&1 | awk '{print $NF}'); [ "$v" = 10.10.1 ] || { echo "refusing $1: RocksDB $v (only 10.10.1 allowed)" >&2; exit 1; }; }
require_10101 "$BIN"
# num = GiB * 2^30 / (key + value)
GIB=${GIB:-1000}
KEY_SIZE=${KEY_SIZE:-24}
VALUE_SIZE=${VALUE_SIZE:-1000}
NUM=$(( GIB * 1073741824 / (KEY_SIZE + VALUE_SIZE) ))
DB=$DB_ROOT/$RUN_ID/baseline
OUT=${OUT_ROOT:-$REPO/experiments/results}/$RUN_ID
mkdir -p "$OUT"
[ -e "$DB" ] && { echo "DB already exists: $DB" | tee -a "$OUT/driver.log"; exit 1; }
mkdir -p "$(dirname "$DB")"

ARGS=(--statistics=1 --stats_interval_seconds=60 --stats_per_interval=1 --report_interval_seconds=1
  --enable_index_compression=false --bloom_bits="${BLOOM_BITS:-10}" --disable_wal=true
  --max_background_jobs="$MAX_BG_JOBS" --subcompactions=1
  --write_buffer_size=67108864 --max_write_buffer_number=16 --min_write_buffer_number_to_merge=1
  --batch_size=1 --threads=1 --memtablerep=vector --allow_concurrent_memtable_write=true
  --seed=12345678 --use_direct_reads=true --use_direct_io_for_flush_and_compaction=true
  --compression_type="${COMPRESSION:-none}" --format_version=7 --target_file_size_base=67108864
  --compaction_style=0 --compaction_pri="${COMPACTION_PRI:-3}" --num_levels=7 --level_compaction_dynamic_level_bytes=false
  --max_bytes_for_level_base="${LEVEL_BASE:-268435456}" --max_bytes_for_level_multiplier="${LEVEL_MULT:-10}"
  --level0_file_num_compaction_trigger=4 --level0_slowdown_writes_trigger=20 --level0_stop_writes_trigger=36
  --soft_pending_compaction_bytes_limit=68719476736 --hard_pending_compaction_bytes_limit=137438953472
  --disable_auto_compactions=false --num="$NUM" --key_size="$KEY_SIZE" --value_size="$VALUE_SIZE"
  --db="$DB" --report_file="$OUT/report.rep"
  --benchmarks=fillrandom,flush,compact0,waitforcompaction,stats,levelstats)

{
  echo "run_id=$RUN_ID"
  echo "started=$(date -Is)"
  echo "dataset=${GIB}GiB key=${KEY_SIZE} value=${VALUE_SIZE} num=${NUM} compression=${COMPRESSION:-none} level_mult=${LEVEL_MULT:-10} level_base=${LEVEL_BASE:-268435456}"
  echo "host=$(hostname) nproc=$(nproc) smt=$(cat /sys/devices/system/cpu/smt/control 2>/dev/null)"
  echo "cpu_governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null)"
  echo "binary=$BIN"
  echo "binary_sha256=$(sha256sum "$BIN" | cut -d' ' -f1)"
  echo "db=$DB"
  echo "fs_before=$(df -B1 --output=used,avail "$(dirname "$DB")" | tail -1)"
} > "$OUT/manifest.txt"
printf '%q ' "$BIN" "${ARGS[@]}" > "$OUT/command.sh"; echo >> "$OUT/command.sh"

echo "[$(date -Is)] LOAD_STARTED" >> "$OUT/driver.log"
t0=$(date +%s.%N)
set +e
# disk bandwidth / CPU / elapsed time: lib/sysmon.py (sysmon.json, per-second sysmon.tsv)
python3 "$REPO/experiments/lib/sysmon.py" run --out "$OUT" --evict "$DB" -- \
  /usr/bin/time -v -o "$OUT/time.txt" "$BIN" "${ARGS[@]}" > "$OUT/stdout_stderr.log" 2>&1
rc=$?
set -e
t1=$(date +%s.%N)
elapsed=$(echo "$t1 - $t0" | bc)
{
  echo "finished=$(date -Is)"
  echo "exit_code=$rc"
  echo "elapsed_sec=$elapsed"
  echo "db_bytes=$(du -sb "$DB" | cut -f1)"
  echo "fs_after=$(df -B1 --output=used,avail "$(dirname "$DB")" | tail -1)"
} >> "$OUT/manifest.txt"
echo "[$(date -Is)] LOAD_DONE rc=$rc elapsed=${elapsed}s" >> "$OUT/driver.log"
exit $rc
