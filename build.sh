#!/usr/bin/env bash
# Builds the db_bench binaries the experiments use (all RocksDB 10.10.1, release mode) and three
# small tools:
#   ./db_bench                              F2Load (this repository)
#   build/rocksdb-10.10.1/db_bench          stock RocksDB 10.10.1: baseline loads and F2Load's settle phase
#   build/rocksdb-10.10.1-ycsb/db_bench     stock RocksDB 10.10.1 with YCSB A-F added to db_bench only
#                                           (fast27_ae/patches/rocksdb-10.10.1-ycsb.patch; library unmodified): all read runs
#   build/rocksdb-10.10.1-profile/db_bench  stock RocksDB 10.10.1 with per-stage flush/compaction timers
#                                           (fast27_ae/patches/rocksdb-10.10.1-profile.patch): Figures 2c and 9
#   build/f2load_keyset_check               compares a DB's key set with the keys fillrandom ingests (Figure 12)
#   build/fillseq_trace                     fillrandom's key set in sorted order, for the fillseq load (Figure 3)
#   build/generate_load_trace_fast          key traces with a chosen key uniqueness (Figures 5 and 13)
#
#   ./build.sh            JOBS (nproc) sets make's parallelism; FORCE=1 rebuilds existing binaries
# Needs GCC/G++ 11 or newer (C++20), make, patch, and git or network access to github.com.
set -euo pipefail

REPO=$(cd "$(dirname "$0")" && pwd)
JOBS=${JOBS:-$(nproc)}
if [ -z "${CXX:-}" ]; then
  if command -v g++-11 >/dev/null; then export CC=gcc-11 CXX=g++-11; else export CC=gcc CXX=g++; fi
fi
major=$("$CXX" -dumpversion | cut -d. -f1)
[ "$major" -ge 11 ] || { echo "$CXX is version $major; GCC 11 or newer is required" >&2; exit 1; }
B=$REPO/build
mkdir -p "$B"

build() { # dir label log
  local dir=$1 label=$2 log=$3
  if [ -x "$dir/db_bench" ] && [ "${FORCE:-0}" != 1 ]; then
    echo "[build] $label: $dir/db_bench exists (FORCE=1 rebuilds)"
  else
    echo "[build] $label: make db_bench in $dir (log: $log)"
    make -C "$dir" DEBUG_LEVEL=0 db_bench -j"$JOBS" > "$log" 2>&1 ||
      { tail -20 "$log"; echo "[build] $label failed; see $log" >&2; exit 1; }
  fi
  local v; v=$("$dir/db_bench" --version 2>&1 | awk '{print $NF}')
  [ "$v" = 10.10.1 ] || { echo "[build] $label reports RocksDB $v, expected 10.10.1" >&2; exit 1; }
}

# Stock RocksDB 10.10.1 source (facebook/rocksdb tag v10.10.1, commit 4595a5e). This repository's
# first commit holds that exact tree, so a clone of this repository needs no network.
fetch_stock() { # dest
  local dest=$1 root
  [ -f "$dest/Makefile" ] && return
  mkdir -p "$dest"
  root=$(git -C "$REPO" rev-list --max-parents=0 HEAD 2>/dev/null || true)
  if [ -n "$root" ] && git -C "$REPO" log -1 --format=%s "$root" | grep -q 'Import RocksDB 10.10.1'; then
    git -C "$REPO" archive "$root" | tar -x -C "$dest"
  else
    git clone -q --depth 1 --branch v10.10.1 https://github.com/facebook/rocksdb.git "$dest.tmp"
    rm -rf "$dest.tmp/.git"; rmdir "$dest"; mv "$dest.tmp" "$dest"
  fi
}

build "$REPO" "F2Load" "$B/f2load.log"

fetch_stock "$B/rocksdb-10.10.1"
build "$B/rocksdb-10.10.1" "stock RocksDB 10.10.1" "$B/rocksdb-10.10.1.log"

if [ ! -f "$B/rocksdb-10.10.1-ycsb/tools/ycsb_generators.h" ]; then
  rm -rf "$B/rocksdb-10.10.1-ycsb"
  fetch_stock "$B/rocksdb-10.10.1-ycsb"
  patch -s -d "$B/rocksdb-10.10.1-ycsb" -p1 < "$REPO/fast27_ae/patches/rocksdb-10.10.1-ycsb.patch"
fi
build "$B/rocksdb-10.10.1-ycsb" "RocksDB 10.10.1 + YCSB" "$B/rocksdb-10.10.1-ycsb.log"

if [ ! -f "$B/rocksdb-10.10.1-profile/monitoring/vcomp_compaction_profiler.h" ]; then
  rm -rf "$B/rocksdb-10.10.1-profile"
  fetch_stock "$B/rocksdb-10.10.1-profile"
  patch -s -d "$B/rocksdb-10.10.1-profile" -p1 < "$REPO/fast27_ae/patches/rocksdb-10.10.1-profile.patch"
fi
build "$B/rocksdb-10.10.1-profile" "RocksDB 10.10.1 + stage timers" "$B/rocksdb-10.10.1-profile.log"

# Key-set checker for Figure 12, linked against the stock library.
if [ ! -x "$B/f2load_keyset_check" ] || [ "${FORCE:-0}" = 1 ]; then
  echo "[build] f2load_keyset_check (log: $B/keyset_check.log)"
  {
    make -C "$B/rocksdb-10.10.1" DEBUG_LEVEL=0 static_lib -j"$JOBS" &&
      "$CXX" -std=c++20 -O2 -DNDEBUG -I "$B/rocksdb-10.10.1/include" "$REPO/tools/f2load_keyset_check.cc" \
        "$B/rocksdb-10.10.1/librocksdb.a" $(grep '^PLATFORM_LDFLAGS=' "$B/rocksdb-10.10.1/make_config.mk" | cut -d= -f2-) \
        -o "$B/f2load_keyset_check"
  } > "$B/keyset_check.log" 2>&1 || { tail -20 "$B/keyset_check.log"; echo "[build] f2load_keyset_check failed" >&2; exit 1; }
fi

# Trace tools, no RocksDB dependency.
for t in fillseq_trace generate_load_trace_fast; do
  if [ ! -x "$B/$t" ] || [ "${FORCE:-0}" = 1 ]; then
    echo "[build] $t"
    "$CXX" -std=c++17 -O3 "$REPO/tools/$t.cc" -o "$B/$t" -lpthread
  fi
done

echo "[build] done"
