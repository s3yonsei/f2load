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
1. [Introduction](#1-introduction)
2. [Artifact components](#2-artifact-components)
3. [Configurations](#3-configurations)
4. [Getting Started Instructions](#4-getting-started-instructions)
5. [Detailed Instructions](#5-detailed-instructions)
6. [Notes for evaluators](#6-notes-for-evaluators)

## 1. Introduction

The artifact supports four claims of the paper. Each is checked on datasets of 1 KB key-value pairs
(1 TB, and 2 TB and 4 TB for the scale test).

Baseline RocksDB takes about 1.1 hours to load 1 TB on the evaluation machine, 2.5 hours for 2 TB and
5.5 hours for 4 TB. Instead of rerunning it, the artifact ships the db_bench output of our baseline
runs on that same machine (`fast27_ae/baseline_logs/`: five loads per size, and YCSB A–F on each 1 TB
DB). Evaluators run only F2Load, and `fast27_ae/report.py` puts their runs next to these logs. The
baseline can still be rerun with `fast27_ae/load_baseline.sh` (§5-1).

* #### C1. Loading speed (Section 5.2) - Figure 8
  F2Load loads the dataset many times faster than baseline RocksDB and writes far less to the device.
  The scale test repeats the loading-time comparison at 2 TB and 4 TB.
* #### C2. Fidelity (Section 5.3) - Figure 10, 11
  The F2Load DB has the same LSM-tree shape as the baseline DB, and YCSB A–F behave the same on both.
* #### C3. Memory (Section 5.5)
  F2Load's peak memory is a small fraction of the dataset size.
* #### C4. Exact key preservation (Section 5.3) - Figure 12
  With exact key preservation on, F2Load recovers almost all ingested keys, never creates a key that
  was not ingested, and loads no slower.

Not covered: the 8 TB and 91 B points of Figure 8, Figure 9 (time breakdown), Figure 13 (other
loading configurations), Figure 14 (KMV sample count) and Figure 15 (Pebble port).

## 2. Artifact components

The code is a fork of RocksDB 10.10.1. The first commit holds the unmodified upstream tree.

| Path | Contents |
|---|---|
| `db/virtual_compaction/` | vSSTs, PLR models, KMV estimation, merging, splitting and materialization |
| `db/db_impl/db_impl_compaction_flush.cc`, `db/version_set.cc` | virtual flush/compaction scheduling inside RocksDB |
| `tools/db_bench_tool.cc` | the `fillvirtual` benchmark that runs an F2Load load |
| `tools/generate_load_trace.py` | key-id traces for skewed inputs ([format](LOAD_TRACE_FORMAT.md)) |
| `build.sh` | builds the three `db_bench` binaries (§4) |
| `kick_the_tires.sh` | the Getting Started check |
| `fast27_ae/run_c1_c3.sh`, `run_c4.sh`, `run_scale.sh` | the experiments of §5 |
| `fast27_ae/report.py` | compares the runs with the baseline logs, claim by claim |
| `fast27_ae/baseline_logs/` | db_bench output of the baseline loads (1, 2, 4 TB) and of YCSB on the 1 TB DBs |
| `tools/f2load_keyset_check.cc` | C4 key-set checker (built by `build.sh` against stock RocksDB) |
| `fast27_ae/load_baseline.sh` | baseline load with stock RocksDB |
| `fast27_ae/load_f2load.sh` | F2Load load |
| `fast27_ae/run_ycsb.py` | YCSB A–F on loaded DBs |
| `fast27_ae/compare_loads.py` | baseline vs. F2Load comparison of one dataset |
| `fast27_ae/lib/` | disk/CPU sampling (`sysmon.py`) and DB staging helpers (`dbutil.py`) |
| `fast27_ae/patches/` | YCSB A–F workloads for `db_bench` of stock RocksDB 10.10.1 |
| `README.rocksdb.md` | upstream RocksDB README |

## 3. Configurations

The paper's experiments ran on a server inside an industry partner's internal network, which cannot
be opened to external users. For the evaluation, we provide SSH access to a server in our lab that we
configured to be as close as possible to it. Absolute numbers on this server differ from those in the
paper, because the CPU, memory and SSD array differ. The claims, however, are ratios between baseline
RocksDB and F2Load on the same machine, and their trends hold on this server: §5 lists the values we
measured on it. The baseline logs in `fast27_ae/baseline_logs/` also come from this server.

| Component | Paper | Provided server |
|---|---|---|
| Processor | Intel Xeon Gold 6336Y × 2, 48 cores | Intel Xeon Gold 6426Y × 2, 32 cores (SMT off) |
| Memory | 1 TB DRAM | 512 GB DRAM |
| SSD | 31 × Samsung PM9A3, RAID-0 | 16 × FADU Delta E1.S NVMe, RAID-0 (60 TB) |
| Threads | 48 | 32 (background jobs and YCSB clients) |
| OS | Ubuntu 20.04, kernel 5.4 | Ubuntu 24.04, kernel 6.8 |

**Note**: For access to the provided server, please refer to HotCRP; we would appreciate it if you
request access there. On another machine, rerun the baseline with `fast27_ae/load_baseline.sh` and
`fast27_ae/run_ycsb.py` instead of using the baseline logs.

## 4. Getting Started Instructions

### 4-1. Requirements

- Linux on x86-64. The paper used Ubuntu 20.04 and kernel 5.4. This artifact was also tested on Ubuntu 24.04 and kernel 6.8.
- GCC/G++ 11 or newer, `make`, `patch`, Python 3.8+, GNU `time` (`/usr/bin/time`) and `bc`. `sysstat` (`mpstat`) is optional.
- A file system on an NVMe SSD for the DBs. Getting Started needs about 30 GiB of free space.

```bash
$ sudo apt install build-essential g++-11 python3 time bc patch sysstat
```

### 4-2. Build

```bash
$ ./build.sh          # 10–20 minutes on 32 cores
```

`build.sh` produces three binaries:

| Binary | Used for |
|---|---|
| `./db_bench` | F2Load (`fillvirtual`) |
| `build/rocksdb-10.10.1/db_bench` | stock RocksDB 10.10.1: baseline loads, and the step that opens an F2Load DB and settles it |
| `build/rocksdb-10.10.1-ycsb/db_bench` | stock RocksDB 10.10.1 whose `db_bench` also runs YCSB A–F: every read benchmark, on both loaders' DBs |

The YCSB patch changes only `tools/db_bench_tool.cc` and adds `tools/ycsb_generators.h`. The RocksDB
library in the last two binaries is the unmodified upstream 10.10.1 code.

### 4-3. Kick the tires

```bash
$ DB_ROOT=/path/on/an/ssd ./kick_the_tires.sh     # about 10 minutes
```

`kick_the_tires.sh` does the following:
1. Loads 10 GiB of 1 KB key-value pairs twice, once with baseline RocksDB and once with F2Load.
2. Runs YCSB C on both DBs for 60 seconds.
3. Prints loading time, device writes, the per-level LSM-tree shape and YCSB throughput side by side.
4. Ends with `PASS` when these checks hold:
   - both loads finished;
   - F2Load is faster and writes less;
   - both trees have the same levels, with the last level within 10%;
   - YCSB ran on both DBs.

**Note**: At this scale the speedup is much smaller than at 1 TB. Getting Started checks that
everything works, not the paper's numbers.

## 5. Detailed Instructions

### 5-1. Loading

Every experiment starts from these loads. `DB_ROOT` must be a directory on the SSD under test.

```bash
$ DB_ROOT=/path/on/the/ssd RUN_ID=base_1t GIB=1000 fast27_ae/load_baseline.sh
$ DB_ROOT=/path/on/the/ssd RUN_ID=f2_1t   GIB=1000 fast27_ae/load_f2load.sh
```

Both loaders use the configuration in §5.1 of the paper:
- 1 KB pairs (24 B keys, 1000 B values).
- No compression, 64 MiB write buffers and SSTs, leveled compaction with a 256 MiB L1 and ×10 per level.
- Direct I/O and 48 background jobs.

Each script's header lists its knobs.
- **Baseline** runs `fillrandom`, then flushes and waits until no compaction is pending.
- **F2Load** runs in two phases. The loading time is phase 1, as in the paper; phase 2 is logged separately.
  1. `fillvirtual` builds and materializes the tree.
  2. Stock RocksDB opens the result and confirms that no compaction is pending.

Logs, `manifest.txt` and per-second disk/CPU samples (`sysmon.tsv`) go to `fast27_ae/results/<RUN_ID>`.

### 5-2. C1, C2 and C3 (about 4.5 hours)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_c1_c3.sh
$ fast27_ae/report.py
```

`run_c1_c3.sh` repeats five times: load 1 TB with F2Load, run YCSB A–F on the DB for 300 seconds
each, then delete the DB. One repetition takes about 50 minutes and needs about 1.1 TB of free space.
`REPS=1` runs a single repetition. Finished repetitions are skipped, so the script can be rerun after
an interruption.

`report.py` prints one section per claim, with the paper's statement and the baseline and F2Load
values side by side:

* #### C1. Loading speed
  Loading time is the mean over the runs; F2Load's loading time is phase 1 (§5-1). Device writes are
  the flush and compaction bytes of the baseline and the bytes written by F2Load.
  Expected on the provided machine: baseline about 4,000 s, F2Load about 110 s (about 37×); writes
  about 14,100 GB vs. 830 GB (about 94% less).
* #### C2. Fidelity
  The number of SSTs and the size of each level, then, for each YCSB workload, throughput, the rate of
  positive lookups (reads of existing keys) and filter checks per read.
  Expected: L2–L5 sizes within about 1%; YCSB throughput within about 2%, with filter checks and
  positive lookups close to the baseline except on YCSB C (see the note).
* #### C3. Memory
  F2Load's peak RSS during loading, as a fraction of the dataset size.
  Expected: about 0.5 GB, 0.05% of the dataset (paper: 0.12% on the paper's machine).

**Note**: In the default mode, F2Load's key set is not exactly the ingested one (§4.3 of the paper),
so YCSB C, whose reads are skewed toward a few hot keys, can show a different positive lookup rate.
C4 covers the mode that preserves the exact key set.

### 5-3. C4. Exact key preservation (about 1 hour)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_c4.sh
$ fast27_ae/report.py
```

`run_c4.sh` repeats five times: load 1 TB with F2Load with exact key preservation on
(`EXACT_MEMBERSHIP=1`), check the key set, run YCSB C for 300 seconds, then delete the DB.

The key-set check (`build/f2load_keyset_check`) rebuilds the keys that db_bench `fillrandom` ingests
from its seed and scans the DB. It prints how many ingested keys the DB holds (`recovered_pct`) and
how many DB keys were never ingested (`extra`).

Expected: `recovered_pct` 100% and `extra` 0 (the paper reports 99.61%; a later fix makes the mode
recover every key); YCSB C positive lookups within 0.3 percentage points of the baseline; loading
time about the same as with the mode off (§5-2).

### 5-4. Scale test (about 20 minutes)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_scale.sh
$ fast27_ae/report.py
```

`run_scale.sh` loads 2 TB and then 4 TB with F2Load and deletes each DB after its load. It needs about
4.5 TB of free space. `report.py` adds the loading times to C1.

Expected: baseline about 9,000 s (2 TB) and 19,800 s (4 TB); F2Load about 250 s and 750 s.

## 6. Notes for evaluators

- **Destructive operations.** The scripts write only under `DB_ROOT` and `fast27_ae/results`.
  - `load_*.sh` refuse to overwrite an existing DB directory.
  - `kick_the_tires.sh` deletes the DBs it created when it finishes; set `KEEP=1` to keep them.
  - `run_*.sh` delete each F2Load DB after measuring it; set `KEEP=1` to keep them.
  - Nothing is ever formatted or trimmed.
