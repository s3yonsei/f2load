# Helpers shared by the run_fig*.sh scripts. Sourced after setting REPO; the caller sets DB_ROOT.
#
# Every load writes its logs to $OUT/<id> (OUT_ROOT, default fast27_ae/results) and its DB to
# $DB_ROOT/<id>. Every YCSB cell writes to $OUT/ycsb/<id>/<db>__<workload>. Finished loads and
# cells are skipped, so a script can be rerun after an interruption.
set -euo pipefail
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the SSD under test}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
BASELINE=${BASELINE:-logs}
case $BASELINE in logs|run) ;; *) echo "BASELINE must be logs or run" >&2; exit 1 ;; esac
mkdir -p "$OUT"

log() { echo "[$(date '+%F %T')] $*"; }

# SCALE_PCT (100) shrinks every dataset to that percentage, for a quick trial of a script.
SCALE_PCT=${SCALE_PCT:-100}
g() { echo $(( $1 * SCALE_PCT / 100 )); }

# Dataset configurations: cfg NAME prints the loader variables of a configuration.
# 1k/91 are 1 KB (24 B keys, 1000 B values) and 91 B (48 B keys, 43 B values) pairs.
cfg() {
  case $1 in
    1k_0.5t) echo GIB=$(g 500) ;;
    1k_1t)   echo GIB=$(g 1000) ;;
    1k_2t)   echo GIB=$(g 2000) ;;
    1k_4t)   echo GIB=$(g 4000) ;;
    1k_8t)   echo GIB=$(g 8000) ;;
    91_0.5t) echo GIB=$(g 500) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91_1t)   echo GIB=$(g 1000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91_2t)   echo GIB=$(g 2000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91_4t)   echo GIB=$(g 4000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91_8t)   echo GIB=$(g 8000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    10k_1t)  echo GIB=$(g 1000) VALUE_SIZE=10216 ;;
    lz4_1k)  echo GIB=$(g 1000) COMPRESSION=lz4 ;;
    lz4_91)  echo GIB=$(g 1000) KEY_SIZE=48 VALUE_SIZE=43 COMPRESSION=lz4 ;;
    256m4)   echo GIB=$(g 1000) LEVEL_MULT=4 ;;
    1024m10) echo GIB=$(g 1000) LEVEL_BASE=1073741824 ;;
    u25)     echo GIB=$(g 1000) TRACE="$(trace 0.25)" ;;
    u50)     echo GIB=$(g 1000) TRACE="$(trace 0.5)" ;;
    u100)    echo GIB=$(g 1000) TRACE="$(trace 1.0)" ;;
    *) echo "unknown configuration $1" >&2; return 1 ;;
  esac
}

# Block cache for YCSB: 50 GiB per TB of data, as in the paper's runs.
cache_gib() { local x; x=$(gib_of "$1"); x=$(( x / 20 )); echo $(( x > 0 ? x : 1 )); }
gib_of() { cfg "$1" | grep -oP 'GIB=\K[0-9]+'; }
kv_of() { local c; c=$(cfg "$1"); echo "$(echo "$c" | grep -oP 'KEY_SIZE=\K[0-9]+' || echo 24):$(echo "$c" | grep -oP 'VALUE_SIZE=\K[0-9]+' || echo 1000)"; }

# trace RATIO: path of the 1 TB key trace with the given key uniqueness, generated on first use
# (tools/generate_load_trace.py, about 10 minutes and 8 GB each). Kept under $DB_ROOT/traces.
trace() {
  local r=$1 t
  t=$DB_ROOT/traces/uniq_$(g 1000)gib_24x1000_u${r/./p}_s12345678.vload
  if [ ! -s "$t" ]; then
    mkdir -p "$DB_ROOT/traces"
    log "generating $t" >&2
    python3 "$REPO/tools/generate_load_trace.py" "$t.tmp" --target-db-gb "$(g 1000)" --key-size 24 \
      --value-size 1000 --unique-ratio "$r" --zipf-alpha 0 --seed 12345678 --progress-every 0 >&2
    mv "$t.tmp" "$t"; mv "$t.tmp.meta.json" "$t.meta.json" 2>/dev/null || true
  fi
  echo "$t"
}

# fillseq_trace: fillrandom's 1 TB key set in sorted order (build/fillseq_trace, under a minute)
fillseq_trace() {
  local t=$DB_ROOT/traces/fillseq_$(g 1000)gib_24x1000_s12345678.vload
  if [ ! -s "$t" ]; then
    mkdir -p "$DB_ROOT/traces"
    "$REPO/build/fillseq_trace" --out "$t.tmp" --num $(( $(g 1000) * 1073741824 / 1024 )) >&2
    mv "$t.tmp" "$t"
  fi
  echo "$t"
}

done_load() { grep -q 'LOAD_DONE rc=0' "$OUT/$1/driver.log" 2>/dev/null; }

# load LOADER ID [VAR=value...]: run load_baseline.sh or load_f2load.sh into $DB_ROOT/ID.
# A finished load whose DB was deleted is not repeated; one whose DB is needed again is reloaded.
load() {
  local loader=$1 id=$2; shift 2
  if done_load "$id" && { [ -z "${NEED_DB:-}" ] || [ -e "$DB_ROOT/$id" ]; }; then
    log "[$id] load done earlier"; return
  fi
  if [ -e "$DB_ROOT/$id" ]; then
    echo "[$id] $DB_ROOT/$id is left from an unfinished load; remove it and $OUT/$id, then rerun" >&2
    exit 1
  fi
  rm -rf "${OUT:?}/$id"
  # the baseline replays a key trace only in MODE=trace
  if [ "$loader" = baseline ] && [[ " $* " == *" TRACE="* ]] && [[ " $* " != *" MODE="* ]]; then set -- "$@" MODE=trace; fi
  log "[$id] $loader $*"
  env "$@" OUT_ROOT="$OUT" DB_ROOT="$DB_ROOT" RUN_ID="$id" "$REPO/fast27_ae/load_$loader.sh"
  done_load "$id" || { echo "[$id] load failed; see $OUT/$id" >&2; exit 1; }
}

# ycsb_done ID DBNAME LETTERS: true when every cell has a result.
ycsb_done() {
  local w name
  for w in $(echo "$3" | grep -o .); do
    name=workload$w; [ "$w" = m ] && name=mixgraph
    [ -f "$OUT/ycsb/$1/${2}__$name/result.json" ] || return 1
  done
}

# ycsb ID DBNAME CFG LETTERS [run_ycsb.py options]: YCSB/MixGraph cells on $DB_ROOT/ID/DBNAME.
ycsb() {
  local id=$1 db=$2 c=$3 letters=$4; shift 4
  ycsb_done "$id" "$db" "$letters" && { log "[$id] $letters done earlier"; return; }
  [ -e "$DB_ROOT/$id/$db" ] || { echo "[$id] $DB_ROOT/$id/$db is missing (deleted?); rerun with KEEP=1 or remove $OUT/$id" >&2; exit 1; }
  local kv; kv=$(kv_of "$c")
  python3 "$REPO/fast27_ae/run_ycsb.py" --run-id "ycsb/$id" --db-root "$DB_ROOT/$id" --out-root "$OUT" \
    --staging-root "$DB_ROOT/${id}_staging" --dbs "$db:$(gib_of "$c"):${kv%:*}:${kv#*:}" --workloads "$letters" \
    --duration "${YCSB_SECONDS:-300}" --cache-gib "$(cache_gib "$c")" "$@"
  rm -rf "${DB_ROOT:?}/${id}_staging"
}

# drop ID: delete the DB unless KEEP=1.
drop() { [ "${KEEP:-0}" = 1 ] || rm -rf "${DB_ROOT:?}/$1"; }

# f2 ID CFG [VAR=value...] / base ID CFG [VAR=value...]: load one configuration with either loader,
# then delete the DB.
f2()   { local id=$1 c=$2; shift 2; load f2load "$id" $(cfg "$c") "$@"; drop "$id"; }
base() { local id=$1 c=$2; shift 2; load baseline "$id" $(cfg "$c") "$@"; drop "$id"; }

# measure LOADER ID CFG LETTERS [VAR=value...]: load, run the YCSB/MixGraph cells, delete the DB.
measure() {
  local loader=$1 id=$2 c=$3 letters=$4 db; shift 4
  db=f2load; [ "$loader" = baseline ] && db=baseline
  if done_load "$id" && ycsb_done "$id" "$db" "$letters"; then log "[$id] done earlier"; return; fi
  NEED_DB=1 load "$loader" "$id" $(cfg "$c") "$@"
  ycsb "$id" "$db" "$c" "$letters" ${YCSB_ARGS:-}
  drop "$id"
}
