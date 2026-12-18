#!/usr/bin/env bash
# F2Load load, in two timed phases:
#   phase1  F2Load db_bench fillvirtual (virtual flush/compaction, then materialization) -> $DB_ROOT/$RUN_ID/f2load_materialized
#   stage   hard-link the SSTs and copy the metadata to $DB_ROOT/$RUN_ID/f2load (not timed)
#   phase2  stock RocksDB 10.10.1 reopens the DB and waits until no compaction is pending
# The loading time is phase1; phase2 is recorded separately.
#
#   DB_ROOT=/path/on/the/ssd RUN_ID=f2load_100gb GIB=100 fast27_ae/load_f2load.sh
#
# Required:  DB_ROOT     directory on the device under test
#            RUN_ID      name of this run
# Optional:  GIB (1000)  dataset size in GiB; KEY_SIZE (24) / VALUE_SIZE (1000) give the 1 KB pairs,
#                        48 / 43 the 91 B pairs
#            THREADS (32)          background jobs and materialization workers
#            EXACT_MEMBERSHIP (0)  1 turns on exact key preservation (the per-key membership bitmaps)
#            PLR_ERROR_BOUND (16), KMV_SAMPLES (512), KMV_RANGE_BUCKETS (8)
#            TRACE                 key-id trace for skewed inputs (tools/generate_load_trace.py)
#            P1_EXTRA              extra fillvirtual flags
#            MAX_BG_JOBS, COMPRESSION, BLOOM_BITS, COMPACTION_PRI, LEVEL_BASE, LEVEL_MULT as in load_baseline.sh
#            F2, CLEAN             F2Load and stock db_bench (default: the builds from build.sh)
#            OUT_ROOT              where logs go (default fast27_ae/results); this run writes $OUT_ROOT/$RUN_ID
set -euo pipefail
# RocksDB keeps every SST of a 1 TB DB open (over 10,000 files), more than the usual soft limit
ulimit -n "$(ulimit -Hn)" 2>/dev/null || true

REPO=$(cd "$(dirname "$0")/.." && pwd)
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the device under test}
RUN_ID=${RUN_ID:?set RUN_ID}
THREADS=${THREADS:-32}
MAX_BG_JOBS=${MAX_BG_JOBS:-$THREADS}
F2=${F2:-$REPO/db_bench}
CLEAN=${CLEAN:-$REPO/build/rocksdb-10.10.1/db_bench}
# Every experiment uses RocksDB 10.10.1.
require_10101() { local v; v=$("$1" --version 2>&1 | awk '{print $NF}'); [ "$v" = 10.10.1 ] || { echo "refusing $1: RocksDB $v (only 10.10.1 allowed)" >&2; exit 1; }; }
require_10101 "$F2"; require_10101 "$CLEAN"
GIB=${GIB:-1000}
KEY_SIZE=${KEY_SIZE:-24}
VALUE_SIZE=${VALUE_SIZE:-1000}
NUM=$(( GIB * 1073741824 / (KEY_SIZE + VALUE_SIZE) ))
EXACT=--vcomp_exact_membership=true
[ "${EXACT_MEMBERSHIP:-0}" = 0 ] && EXACT=--vcomp_exact_membership=false
DBROOT=$DB_ROOT/$RUN_ID
DB_M=$DBROOT/f2load_materialized
DB_F=$DBROOT/f2load
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}/$RUN_ID
mkdir -p "$OUT"
[ -e "$DBROOT" ] && { echo "DB root already exists: $DBROOT" | tee -a "$OUT/driver.log"; exit 1; }
mkdir -p "$DBROOT"

COMMON=(--statistics=1 --stats_interval_seconds=60 --stats_per_interval=1 --report_interval_seconds=1
  --enable_index_compression=false --bloom_bits="${BLOOM_BITS:-10}" --disable_wal=true
  --max_background_jobs="$MAX_BG_JOBS" --subcompactions=1
  --write_buffer_size=67108864 --max_write_buffer_number=16 --min_write_buffer_number_to_merge=1
  --batch_size=1 --threads=1 --memtablerep=vector --allow_concurrent_memtable_write=true
  --seed=12345678 --use_direct_reads=true --use_direct_io_for_flush_and_compaction=true
  --compression_type="${COMPRESSION:-none}" --format_version=6 --target_file_size_base=67108864
  --compaction_style=0 --compaction_pri="${COMPACTION_PRI:-3}" --num_levels=7 --level_compaction_dynamic_level_bytes=false
  --max_bytes_for_level_base="${LEVEL_BASE:-268435456}" --max_bytes_for_level_multiplier="${LEVEL_MULT:-10}"
  --level0_file_num_compaction_trigger=4 --level0_slowdown_writes_trigger=20 --level0_stop_writes_trigger=36
  --soft_pending_compaction_bytes_limit=68719476736 --hard_pending_compaction_bytes_limit=137438953472
  --disable_auto_compactions=false --num="$NUM" --key_size="$KEY_SIZE" --value_size="$VALUE_SIZE")
P1=("${COMMON[@]}" --db="$DB_M" --report_file="$OUT/phase1/report.rep"
  --benchmarks=fillvirtual,flush,compact0,waitforcompaction,stats,levelstats
  --use_virtual_compaction=true --plr_error_bound="${PLR_ERROR_BOUND:-16}" --memtable_flush_size=64
  --vcomp_kmv_samples="${KMV_SAMPLES:-512}" --vcomp_kmv_range_buckets="${KMV_RANGE_BUCKETS:-8}"
  --vcomp_register_batch_max=256 --vcomp_visible_l0_batch_mb=0
  --vcomp_log_apply_timing=false --vcomp_sort_detail_timing=false
  --vcomp_phase1_shards=8 --vcomp_materialize_workers="$THREADS" "$EXACT")
[ -n "${TRACE:-}" ] && P1+=(--load_trace_file="$TRACE")
[ -n "${P1_EXTRA:-}" ] && read -ra _x <<< "$P1_EXTRA" && P1+=("${_x[@]}")
P2=("${COMMON[@]}" --db="$DB_F" --report_file="$OUT/phase2/report.rep"
  --benchmarks=waitforcompaction,stats,levelstats --use_existing_db=true)

{
  echo "run_id=$RUN_ID"
  echo "started=$(date -Is)"
  echo "host=$(hostname) nproc=$(nproc) smt=$(cat /sys/devices/system/cpu/smt/control 2>/dev/null) threads=$THREADS max_background_jobs=$MAX_BG_JOBS"
  echo "cpu_governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null)"
  echo "f2_binary=$F2"
  echo "f2_sha256=$(sha256sum "$F2" | cut -d' ' -f1)"
  echo "clean_binary=$CLEAN"
  echo "clean_sha256=$(sha256sum "$CLEAN" | cut -d' ' -f1)"
  echo "dataset=${GIB}GiB key=$KEY_SIZE value=$VALUE_SIZE num=$NUM compression=${COMPRESSION:-none} level_base=${LEVEL_BASE:-268435456} level_mult=${LEVEL_MULT:-10} trace=${TRACE:-} exact=$EXACT p1_extra=${P1_EXTRA:-}"
  echo "vcomp_env=$(env | grep '^VCOMP_' | sort | tr '\n' ' ')"
  echo "fs_before=$(df -B1 --output=used,avail "$DBROOT" | tail -1)"
} > "$OUT/manifest.txt"

phase() { # name binary args...
  local name=$1 bin=$2; shift 2
  mkdir -p "$OUT/$name"
  printf '%q ' "$bin" "$@" > "$OUT/$name/command.sh"; echo >> "$OUT/$name/command.sh"
  echo "[$(date -Is)] ${name}_STARTED" >> "$OUT/driver.log"
  local t0 t1 rc mp=
  t0=$(date +%s.%N)
  # per-CPU utilization every second, if sysstat is installed
  if command -v mpstat >/dev/null; then LC_ALL=C mpstat -P ALL 1 > "$OUT/$name/mpstat.log" 2>&1 & mp=$!; fi
  set +e
  # disk bandwidth / CPU / elapsed time: lib/sysmon.py (sysmon.json, per-second sysmon.tsv)
  python3 "$REPO/fast27_ae/lib/sysmon.py" run --out "$OUT/$name" --evict "$EVICT" -- \
    /usr/bin/time -v -o "$OUT/$name/time.txt" "$bin" "$@" > "$OUT/$name/stdout_stderr.log" 2>&1
  rc=$?
  set -e
  t1=$(date +%s.%N)
  [ -n "$mp" ] && kill "$mp" 2>/dev/null || true
  echo "${name}_exit_code=$rc" >> "$OUT/manifest.txt"
  echo "${name}_elapsed_sec=$(echo "$t1 - $t0" | bc)" >> "$OUT/manifest.txt"
  echo "[$(date -Is)] ${name}_DONE rc=$rc" >> "$OUT/driver.log"
  return $rc
}

fail() { echo "[$(date -Is)] LOAD_DONE rc=1 ($1)" >> "$OUT/driver.log"; exit 1; }

# phase1 evicts the trace (if any) from the page cache; the device is taken from the DB path
EVICT=${TRACE:-$DB_M} phase phase1 "$F2" "${P1[@]}" || fail "phase1 failed"
grep -q 'Phase 2 (materialization): .*, [1-9][0-9]* keys written' "$OUT/phase1/stdout_stderr.log" || fail "materialization incomplete"
grep -q 'L0 visible window final: .*pending=0 visible=0' "$OUT/phase1/stdout_stderr.log" || fail "virtual L0 not drained"

# Stage: hard-link SST/blob files, copy the other files except LOG/LOCK.
t0=$(date +%s.%N)
mkdir "$DB_F"
for f in "$DB_M"/*; do
  n=$(basename "$f")
  [ -f "$f" ] || continue
  case $n in LOG|LOCK|LOG.old.*) continue ;; esac
  case $n in *.sst|*.blob) ln "$f" "$DB_F/$n" ;; *) cp -p "$f" "$DB_F/$n" ;; esac
done
echo "stage_elapsed_sec=$(echo "$(date +%s.%N) - $t0" | bc) (excluded)" >> "$OUT/manifest.txt"

EVICT=$DB_F phase phase2 "$CLEAN" "${P2[@]}" || fail "phase2 failed"
pend=$(grep -oE 'Estimated pending compaction bytes: *[0-9]+' "$OUT/phase2/stdout_stderr.log" | tail -1 | grep -oE '[0-9]+$' || echo '?')
echo "pending_after_settle=$pend" >> "$OUT/manifest.txt"
# The materialized copy shares its SSTs with $DB_F; dropping it frees only its metadata.
rm -rf "${DB_M:?}"
{
  echo "finished=$(date -Is)"
  echo "db_bytes_final=$(du -sb "$DB_F" | cut -f1)"
  echo "fs_after=$(df -B1 --output=used,avail "$DBROOT" | tail -1)"
} >> "$OUT/manifest.txt"
echo "[$(date -Is)] LOAD_DONE rc=0" >> "$OUT/driver.log"
