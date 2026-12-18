#!/usr/bin/env bash
# Baseline load: stock RocksDB 10.10.1 db_bench fillrandom, then flush and wait until no compaction is pending.
# MODE picks one of the loading alternatives of §3.1 instead, and TRACE replays a key trace.
#
#   DB_ROOT=/path/on/the/ssd RUN_ID=baseline_100gb GIB=100 fast27_ae/load_baseline.sh
#
# Required:  DB_ROOT     directory on the device under test; the DB goes to $DB_ROOT/$RUN_ID/baseline
#            RUN_ID      name of this run
# Optional:  GIB (1000)  dataset size in GiB; KEY_SIZE (24) / VALUE_SIZE (1000) give the 1 KB pairs,
#                        48 / 43 the 91 B pairs
#            MAX_BG_JOBS (32), COMPRESSION (none), BLOOM_BITS (10), COMPACTION_PRI (3),
#            LEVEL_BASE (268435456), LEVEL_MULT (10)
#            MODE (fillrandom)  fillrandom: incremental construction (the baseline)
#                               flushonly: compaction disabled, every SST stays in L0
#                               trace: insert the key ids of TRACE in order (key uniqueness, fillseq)
#            TRACE       VLOADTR1 key trace for MODE=trace (build/fillseq_trace, tools/generate_load_trace.py)
#            PROFILE=1   per-stage flush/compaction timers (build/rocksdb-10.10.1-profile); writes
#                        flush_breakdown_summary.tsv and compaction_breakdown_summary.tsv
#            BIN         db_bench to use (default: the stock build from build.sh)
#            OUT_ROOT    where logs go (default fast27_ae/results); this run writes $OUT_ROOT/$RUN_ID
set -euo pipefail
# RocksDB keeps every SST of a 1 TB DB open (over 10,000 files), more than the usual soft limit
ulimit -n "$(ulimit -Hn)" 2>/dev/null || true

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
RUN_ID=${RUN_ID:?set RUN_ID}
MAX_BG_JOBS=${MAX_BG_JOBS:-32}
MODE=${MODE:-fillrandom}
case $MODE in
  fillrandom|flushonly) BIN=${BIN:-$REPO/build/rocksdb-10.10.1/db_bench} ;;
  # stock db_bench cannot replay a trace; F2Load's db_bench does with virtual compaction off,
  # which leaves RocksDB's write path unchanged
  trace) BIN=${BIN:-$REPO/db_bench}; [ -f "${TRACE:-}" ] || { echo "MODE=trace needs TRACE=<file>" >&2; exit 1; } ;;
  *) echo "unknown MODE=$MODE" >&2; exit 1 ;;
esac
[ "${PROFILE:-0}" = 1 ] && BIN=$REPO/build/rocksdb-10.10.1-profile/db_bench
# Every experiment uses RocksDB 10.10.1.
require_10101() { local v; v=$("$1" --version 2>&1 | awk '{print $NF}'); [ "$v" = 10.10.1 ] || { echo "refusing $1: RocksDB $v (only 10.10.1 allowed)" >&2; exit 1; }; }
require_10101 "$BIN"
# num = GiB * 2^30 / (key + value)
GIB=${GIB:-1000}
KEY_SIZE=${KEY_SIZE:-24}
VALUE_SIZE=${VALUE_SIZE:-1000}
NUM=$(( GIB * 1073741824 / (KEY_SIZE + VALUE_SIZE) ))
DB=$DB_ROOT/$RUN_ID/baseline
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}/$RUN_ID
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
  --num="$NUM" --key_size="$KEY_SIZE" --value_size="$VALUE_SIZE"
  --db="$DB" --report_file="$OUT/report.rep")
case $MODE in
  fillrandom|trace)
    ARGS+=(--level0_file_num_compaction_trigger=4 --level0_slowdown_writes_trigger=20 --level0_stop_writes_trigger=36
      --soft_pending_compaction_bytes_limit=68719476736 --hard_pending_compaction_bytes_limit=137438953472
      --disable_auto_compactions=false) ;;
  flushonly)
    ARGS+=(--level0_file_num_compaction_trigger=1073741824 --level0_slowdown_writes_trigger=1073741824
      --level0_stop_writes_trigger=1073741824 --soft_pending_compaction_bytes_limit=0
      --hard_pending_compaction_bytes_limit=0 --disable_auto_compactions=true
      --benchmarks=fillrandom,flush,stats,levelstats) ;;
esac
[ "$MODE" = fillrandom ] && ARGS+=(--benchmarks=fillrandom,flush,compact0,waitforcompaction,stats,levelstats)
[ "$MODE" = trace ] && ARGS+=(--benchmarks=baseload,flush,compact0,waitforcompaction,stats,levelstats
  --load_trace_file="$TRACE" --use_virtual_compaction=false)

{
  echo "run_id=$RUN_ID"
  echo "started=$(date -Is)"
  echo "mode=$MODE trace=${TRACE:-} profile=${PROFILE:-0}"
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
python3 "$REPO/fast27_ae/lib/sysmon.py" run --out "$OUT" --evict "$DB" -- \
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
if [ "${PROFILE:-0}" = 1 ]; then
  # the timers are in the RocksDB LOG; summarize them, then keep the LOG files compressed
  mkdir -p "$OUT/rocksdb_log"
  python3 "$REPO/fast27_ae/lib/summarize_flush_breakdown.py" "$DB"/LOG* -o "$OUT/flush_breakdown_summary.tsv"
  python3 "$REPO/fast27_ae/lib/summarize_compaction_breakdown.py" "$DB"/LOG* -o "$OUT/compaction_breakdown_summary.tsv"
  for f in "$DB"/LOG*; do gzip -c "$f" > "$OUT/rocksdb_log/$(basename "$f").gz"; done
fi
echo "[$(date -Is)] LOAD_DONE rc=$rc elapsed=${elapsed}s" >> "$OUT/driver.log"
exit $rc
