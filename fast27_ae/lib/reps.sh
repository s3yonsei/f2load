# Helpers shared by run_c1_c3.sh, run_c4.sh and run_scale.sh; sourced with REPO, DB_ROOT, GIB and OUT set.
# OUT (OUT_ROOT, default fast27_ae/results) holds every run's logs.

# load_once RUN_ID [VAR=value...]: F2Load load into $DB_ROOT/RUN_ID unless it already finished.
load_once() {
  local id=$1; shift
  if grep -q 'LOAD_DONE rc=0' "$OUT/$id/driver.log" 2>/dev/null; then
    echo "[$id] load done earlier"; return
  fi
  if [ -e "$DB_ROOT/$id" ]; then
    echo "[$id] $DB_ROOT/$id is left from an unfinished load; remove it and $OUT/$id, then rerun" >&2
    exit 1
  fi
  rm -rf "${OUT:?}/$id"
  echo "[$id] loading ${GIB} GiB ($(date '+%F %T'))"
  env "$@" OUT_ROOT="$OUT" DB_ROOT="$DB_ROOT" RUN_ID="$id" GIB="$GIB" "$REPO/fast27_ae/load_f2load.sh"
  echo "[$id] loaded: phase1 $(grep -oP '^phase1_elapsed_sec=\K[0-9.]+' "$OUT/$id/manifest.txt") s"
}

# ycsb_once RUN_ID YCSB_RUN_ID WORKLOAD_LETTERS: YCSB on $DB_ROOT/RUN_ID/f2load; finished cells are skipped.
ycsb_once() {
  local id=$1 run=$2 letters=$3 w missing=
  for w in $(echo "$letters" | grep -o .); do
    [ -f "$OUT/$run/$id/f2load__workload$w/result.json" ] || missing=1
  done
  [ -z "$missing" ] && { echo "[$id] YCSB done earlier"; return; }
  python3 "$REPO/fast27_ae/run_ycsb.py" --run-id "$run" --db-root "$DB_ROOT" --out-root "$OUT" \
    --staging-root "$DB_ROOT/${id}_staging" --dbs "$id/f2load:$GIB" --workloads "$letters" \
    --duration "${YCSB_SECONDS:-300}" --cache-gib "${CACHE_GIB:-50}"
  rm -rf "${DB_ROOT:?}/${id}_staging"
}

# drop_db RUN_ID: delete the loaded DB unless KEEP=1.
drop_db() {
  [ "${KEEP:-0}" = 1 ] && return
  rm -rf "${DB_ROOT:?}/$1"
}
