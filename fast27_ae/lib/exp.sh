# Helpers shared by the run_fig*.sh scripts. Sourced after setting REPO; the caller sets DB_ROOT.
#
# Every load writes its logs to $OUT/<id> (OUT_ROOT, default fast27_ae/results) and its DB to
# $DB_ROOT/<id>. F2Load DBs are deleted once measured; baseline DBs are kept (see drop). Every YCSB
# cell writes to $OUT/ycsb/<id>/<db>__<workload>. Finished loads and
# cells are skipped, so a script can be rerun after an interruption.
set -euo pipefail
# RocksDB keeps every SST of a 1 TB DB open (over 10,000 files), more than the usual soft limit
ulimit -n "$(ulimit -Hn)" 2>/dev/null || true
DB_ROOT=${DB_ROOT:?set DB_ROOT to a directory on the SSD under test}
OUT=${OUT_ROOT:-$REPO/fast27_ae/results}
BASELINE=${BASELINE:-logs}
case $BASELINE in logs|run) ;; *) echo "BASELINE must be logs or run" >&2; exit 1 ;; esac
mkdir -p "$OUT"

# a line that starts with \r\033[K overwrites the progress bar instead of following it
log() { [ -t 1 ] && printf '\r\033[K'; echo "[$(date '+%F %T')] $*"; }

# Progress. A script declares how many steps it has (steps N) and announces each one (step NAME).
# While a load or a YCSB run is going, a progress bar is redrawn on the terminal every second. When the
# output is not a terminal (e.g. redirected to a file), a status line is written every minute instead.
STEP=0 STEPS=0 MON=
steps() { STEPS=$1; }
step() { STEP=$((STEP + 1)); log "== step $STEP of $STEPS: $*"; }
trap '[ -n "$MON" ] && kill "$MON" 2>/dev/null; [ -t 2 ] && printf "\r\033[K" >&2; true' EXIT

# status KIND ID ARG...: "PERCENT TEXT" on what a running load or YCSB run has done so far
# (PERCENT is - when it cannot be known)
status() {
  local kind=$1 id=$2 ops done n
  case $kind in
    baseline)   # ARG: number of keys to insert (0 when unknown)
      ops=$(awk -F, 'NR > 1 { s += $2 } END { printf "%d", s }' "$OUT/$id/report.rep" 2>/dev/null || echo 0)
      if [ "$3" -gt 0 ] && [ "$ops" -lt "$3" ]; then echo "$(( ops * 100 / $3 )) inserting keys"
      elif [ "$3" -gt 0 ]; then echo "- waiting for the last flushes and compactions"
      else echo "- $ops keys inserted"; fi ;;
    f2load)
      case $(grep -o 'phase[12]_STARTED' "$OUT/$id/driver.log" 2>/dev/null | tail -1) in
        phase2_STARTED) echo "- phase 2 of 2, stock RocksDB checks the DB" ;;
        *) echo "- phase 1 of 2, F2Load builds the DB" ;;
      esac ;;
    ycsb)       # ARG: DB name, workload letters, seconds the current cell has run
      n=${#4}; done=$(ls "$OUT/ycsb/$id"/"$3"__*/result.json 2>/dev/null | wc -l)
      ops=$(( $5 * 100 / (${YCSB_SECONDS:-300} + 60) )); [ "$ops" -gt 99 ] && ops=99
      echo "$(( (done * 100 + (done < n ? ops : 0)) / n )) YCSB cell $(( done < n ? done + 1 : n )) of $n" ;;
  esac
}

# bar PERCENT: a 30-character bar, or a moving block when the percentage is unknown
bar() {
  local b='##############################' e='..............................' k
  if [ "$1" = - ]; then k=$(( $(date +%s) % 27 )); echo "[${e:0:k}<=>${e:0:27-k}]  --%"
  else k=$(( $1 * 30 / 100 )); printf '[%s%s] %3d%%' "${b:0:k}" "${e:0:30-k}" "$1"; fi
}

# monitor KIND ID ARG...: show progress until stopped (unmonitor)
monitor() {
  local t0; t0=$(date +%s)
  ( set +eu +o pipefail   # a failed probe must not stop the monitor
    cell=$t0 last=0
    while sleep 1; do
      now=$(date +%s); el=$(( now - t0 ))
      if [ "$1" = ycsb ]; then   # time the current cell has run, for its share of the bar
        d=$(ls "$OUT/ycsb/$2"/"$3"__*/result.json 2>/dev/null | wc -l)
        [ "$d" != "$last" ] && { cell=$now; last=$d; }
        set -- "${@:1:4}" $(( now - cell ))
      fi
      read -r pct text <<< "$(status "$@")"
      t=$(printf '%d:%02d:%02d' $(( el / 3600 )) $(( el % 3600 / 60 )) $(( el % 60 )))
      if [ -t 2 ]; then
        printf '\r\033[K%s  step %s/%s %s: %s  %s' "$(bar "$pct")" "$STEP" "$STEPS" "$2" "$text" "$t" >&2
      elif [ $(( el % ${PROGRESS_SECS:-60} )) = 0 ]; then
        log "   [$2] ${pct}% $text, $t elapsed" | sed 's/ -% / /'
      fi
    done ) &
  MON=$!
}
unmonitor() { [ -n "$MON" ] && kill "$MON" 2>/dev/null; MON=; [ -t 2 ] && printf '\r\033[K' >&2; true; }

# SCALE_PCT (100) shrinks every dataset to that percentage, for a quick trial of a script.
SCALE_PCT=${SCALE_PCT:-100}
g() { echo $(( $1 * SCALE_PCT / 100 )); }

# Dataset configurations: cfg NAME prints the loader variables of a configuration. A name gives the
# pair size (1kb is 24 B keys and 1000 B values, 91b is 48 B keys and 43 B values), the dataset size,
# and what differs from the default tree: lz4 compression, the L1 size and level multiplier, or the
# share of unique keys in the inserts.
cfg() {
  case $1 in
    1kb_500gb)          echo GIB=$(g 500) ;;
    1kb_1tb)            echo GIB=$(g 1000) ;;
    1kb_2tb)            echo GIB=$(g 2000) ;;
    1kb_4tb)            echo GIB=$(g 4000) ;;
    1kb_8tb)            echo GIB=$(g 8000) ;;
    91b_500gb)          echo GIB=$(g 500) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91b_1tb)            echo GIB=$(g 1000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91b_2tb)            echo GIB=$(g 2000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91b_4tb)            echo GIB=$(g 4000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    91b_8tb)            echo GIB=$(g 8000) KEY_SIZE=48 VALUE_SIZE=43 ;;
    10kb_1tb)           echo GIB=$(g 1000) VALUE_SIZE=10216 ;;
    1kb_1tb_lz4)        echo GIB=$(g 1000) COMPRESSION=lz4 ;;
    91b_1tb_lz4)        echo GIB=$(g 1000) KEY_SIZE=48 VALUE_SIZE=43 COMPRESSION=lz4 ;;
    1kb_1tb_l1-256mb-x4) echo GIB=$(g 1000) LEVEL_MULT=4 ;;
    1kb_1tb_l1-1gb)     echo GIB=$(g 1000) LEVEL_BASE=1073741824 ;;
    1kb_1tb_uniq25)     echo GIB=$(g 1000) TRACE="$(trace 0.25)" ;;
    1kb_1tb_uniq50)     echo GIB=$(g 1000) TRACE="$(trace 0.5)" ;;
    1kb_1tb_uniq100)    echo GIB=$(g 1000) TRACE="$(trace 1.0)" ;;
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
    # an unfinished F2Load DB is cheap to rebuild; an unfinished baseline DB is left to the user
    case $id in
      f2load_*) log "[$id] removing the DB left from an unfinished load"; rm -rf "${DB_ROOT:?}/$id" ;;
      *) echo "[$id] $DB_ROOT/$id is left from an unfinished load; remove it and $OUT/$id, then rerun" >&2; exit 1 ;;
    esac
  fi
  # an unfinished load starts over; a finished one loaded again keeps its other results (e.g. keyset.txt)
  done_load "$id" || rm -rf "${OUT:?}/$id"
  # the baseline replays a key trace only in MODE=trace
  if [ "$loader" = baseline ] && [[ " $* " == *" TRACE="* ]] && [[ " $* " != *" MODE="* ]]; then set -- "$@" MODE=trace; fi
  log "[$id] $loader $*"
  # keys to insert, for the baseline's progress line (unknown when a trace is replayed)
  local gib=1000 k=24 v=1000 a
  for a in "$@"; do
    case $a in GIB=*) gib=${a#*=} ;; KEY_SIZE=*) k=${a#*=} ;; VALUE_SIZE=*) v=${a#*=} ;; MODE=trace) gib=0 ;; esac
  done
  monitor "$loader" "$id" $(( gib * 1073741824 / (k + v) ))
  env "$@" OUT_ROOT="$OUT" DB_ROOT="$DB_ROOT" RUN_ID="$id" "$REPO/fast27_ae/load_$loader.sh" || true
  unmonitor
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
  [ -e "$DB_ROOT/$id/$db" ] || { echo "[$id] $DB_ROOT/$id/$db is missing; remove $OUT/$id to load it again" >&2; exit 1; }
  local kv; kv=$(kv_of "$c")
  monitor ycsb "$id" "$db" "$letters"
  python3 "$REPO/fast27_ae/run_ycsb.py" --run-id "ycsb/$id" --db-root "$DB_ROOT/$id" --out-root "$OUT" \
    --staging-root "$DB_ROOT/${id}_staging" --dbs "$db:$(gib_of "$c"):${kv%:*}:${kv#*:}" --workloads "$letters" \
    --duration "${YCSB_SECONDS:-300}" --cache-gib "$(cache_gib "$c")" "$@" |
    while IFS= read -r l; do [ -t 1 ] && printf '\r\033[K'; printf '%s\n' "$l"; done
  unmonitor
  rm -rf "${DB_ROOT:?}/${id}_staging"
}

# drop ID: delete an F2Load DB once it is measured, unless KEEP=1, to leave space for the experiments
# that follow; F2Load loads it again in seconds to minutes. The baseline DBs (baseline_*, fillseq_*,
# flushonly_*) take hours to load, so they are kept and later scripts reuse them.
drop() {
  case $1 in f2load_*) [ "${KEEP:-0}" = 1 ] || rm -rf "${DB_ROOT:?}/$1" ;; esac
}

# f2 ID CFG [VAR=value...] / base ID CFG [VAR=value...]: load one configuration with either loader.
f2()   { local id=$1 c=$2; shift 2; load f2load "$id" $(cfg "$c") "$@"; drop "$id"; }
base() { local id=$1 c=$2; shift 2; load baseline "$id" $(cfg "$c") "$@"; drop "$id"; }

# measure LOADER ID CFG LETTERS [VAR=value...]: load (or reuse a kept DB), then run the YCSB/MixGraph cells.
measure() {
  local loader=$1 id=$2 c=$3 letters=$4 db; shift 4
  db=f2load; [ "$loader" = baseline ] && db=baseline
  if done_load "$id" && ycsb_done "$id" "$db" "$letters"; then log "[$id] done earlier"; return; fi
  NEED_DB=1 load "$loader" "$id" $(cfg "$c") "$@"
  ycsb "$id" "$db" "$c" "$letters" ${YCSB_ARGS:-}
  drop "$id"
}
