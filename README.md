# F2Load

F2Load builds the LSM-tree that RocksDB would produce after a long random-insert load, without running
the I/O of flushes and compactions. Flushes and compactions run on virtual SSTs (vSSTs): metadata that
models each sorted run with piecewise linear regression (PLR) and estimates distinct keys with KMV
sketches. Only the final tree is written to the device. Then stock RocksDB 10.10.1 opens it and serves
benchmarks as usual.

## Related Paper

*Fast-Forwarding LSM-Tree Dataset Loading for Fast and Realistic Benchmarking*, FAST '27.
This README is also the guide for the paper's artifact evaluation.

## Contents
1. [About Repository](#about-repository)
2. [Configurations](#configurations)
3. [Getting Started](#getting-started)
4. [Detailed Instructions](#detailed-instructions)
5. [Notes for evaluators](#notes-for-evaluators)

## About Repository

The code is a fork of RocksDB 10.10.1. The first commit holds the unmodified upstream tree.

| Path | Contents |
|---|---|
| `db/virtual_compaction/` | vSSTs, PLR models, KMV estimation, merging, splitting and materialization |
| `db/db_impl/db_impl_compaction_flush.cc`, `db/version_set.cc` | virtual flush/compaction scheduling inside RocksDB |
| `tools/db_bench_tool.cc` | the `fillvirtual` benchmark that runs an F2Load load |
| `tools/generate_load_trace.py` | key-id traces for skewed inputs ([format](LOAD_TRACE_FORMAT.md)) |
| `build.sh` | builds the three `db_bench` binaries below |
| `kick_the_tires.sh` | the Getting Started check |
| `fast27_ae/load_baseline.sh` | baseline load with stock RocksDB |
| `fast27_ae/load_f2load.sh` | F2Load load |
| `fast27_ae/run_ycsb.py` | YCSB A–F on loaded DBs |
| `fast27_ae/compare_loads.py` | baseline vs. F2Load comparison of one dataset |
| `fast27_ae/lib/` | disk/CPU sampling (`sysmon.py`) and DB staging helpers (`dbutil.py`) |
| `fast27_ae/patches/` | YCSB A–F workloads for `db_bench` of stock RocksDB 10.10.1 |
| `README.rocksdb.md` | upstream RocksDB README |

## Configurations

The paper's results come from this machine:

| Component | Specification |
|---|---|
| Processor | Intel Xeon Gold 6336Y × 2, 48 physical cores |
| Memory | 1 TB DRAM |
| SSD | 31 × Samsung PM9A3 in RAID-0 |
| OS | Ubuntu 20.04, kernel 5.4 |

Absolute times depend on the CPU and the SSD array. The claims are stated as ratios between baseline
and F2Load on the same machine.

## Getting Started

### Requirements

- Linux on x86-64. The paper used Ubuntu 20.04 and kernel 5.4. This artifact was also tested on Ubuntu 24.04 and kernel 6.8.
- GCC/G++ 11 or newer, `make`, `patch`, Python 3.8+, GNU `time` (`/usr/bin/time`) and `bc`. `sysstat` (`mpstat`) is optional.
- A file system on an NVMe SSD for the DBs. Getting Started needs about 30 GiB of free space. Full-scale runs need 3 TB or more.

```bash
sudo apt install build-essential g++-11 python3 time bc patch sysstat
```

### Build and check (about 30 minutes)

```bash
./build.sh                                   # 10–20 minutes on 32 cores
DB_ROOT=/path/on/an/ssd ./kick_the_tires.sh  # about 10 minutes
```

`build.sh` produces:

| Binary | Used for |
|---|---|
| `./db_bench` | F2Load (`fillvirtual`) |
| `build/rocksdb-10.10.1/db_bench` | stock RocksDB 10.10.1: baseline loads, and the step that opens an F2Load DB and settles it |
| `build/rocksdb-10.10.1-ycsb/db_bench` | stock RocksDB 10.10.1 whose `db_bench` also runs YCSB A–F: every read benchmark, on both loaders' DBs |

The YCSB patch changes only `tools/db_bench_tool.cc` and adds `tools/ycsb_generators.h`. The RocksDB
library in the last two binaries is the unmodified upstream 10.10.1 code.

`kick_the_tires.sh` does the following:
1. Loads 10 GiB of 1 KB key-value pairs twice, once with baseline RocksDB and once with F2Load.
2. Runs YCSB C on both DBs for 60 seconds.
3. Prints loading time, device writes, the per-level LSM-tree shape and YCSB throughput side by side.
4. Ends with `PASS` when these checks hold:
   - both loads finished;
   - F2Load is faster and writes less;
   - both trees have the same levels, with the last level within 10%;
   - YCSB ran on both DBs.

At this scale the speedup is much smaller than at 1 TB and above. Getting Started checks that everything
works, not the paper's numbers.

## Detailed Instructions

### Loading

```bash
DB_ROOT=/path/on/the/ssd RUN_ID=base_1t GIB=1000 fast27_ae/load_baseline.sh
DB_ROOT=/path/on/the/ssd RUN_ID=f2_1t   GIB=1000 fast27_ae/load_f2load.sh
fast27_ae/compare_loads.py fast27_ae/results/base_1t fast27_ae/results/f2_1t
```

Both loaders use the configuration in §5.1 of the paper:
- 1 KB pairs (24 B keys, 1000 B values); 91 B pairs with `KEY_SIZE=48 VALUE_SIZE=43`.
- No compression, 64 MiB write buffers and SSTs, leveled compaction with a 256 MiB L1 and ×10 per level.
- Direct I/O and 48 background jobs.

Each script's header lists its knobs.
- **Baseline** runs `fillrandom`, then flushes and waits until no compaction is pending.
- **F2Load** runs in two phases. The loading time is phase 1, as in the paper; phase 2 is logged separately.
  1. `fillvirtual` builds and materializes the tree.
  2. Stock RocksDB opens the result and confirms that no compaction is pending.

Logs, `manifest.txt` and per-second disk/CPU samples (`sysmon.tsv`) go to `fast27_ae/results/<RUN_ID>`.

### Benchmarks on loaded DBs

```bash
fast27_ae/run_ycsb.py --run-id ycsb_1t --db-root /path/on/the/ssd \
    --dbs base_1t/baseline:1000,f2_1t/f2load:1000 --workloads abcdef --duration 300 --cache-gib 50
```

- Each cell runs on a copy of the DB whose SSTs are hard-linked, so the loaded DBs stay unchanged and can be reused.
- Results go to `fast27_ae/results/<run-id>/<db>__<workload>/result.json`. They include throughput, latency percentiles, filter probes, positive lookups and compaction I/O.

### Claims and the experiments behind them

*(to be added: one row per claim with its figure, script, expected values, runtime and output)*

## Notes for evaluators

- **Destructive operations.** The scripts write only under `DB_ROOT` and `fast27_ae/results`.
  - `load_*.sh` refuse to overwrite an existing DB directory.
  - `kick_the_tires.sh` deletes the DBs it created when it finishes; set `KEEP=1` to keep them.
  - Nothing is ever formatted or trimmed.
