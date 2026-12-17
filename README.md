# F2Load

F2Load is a dataset loader for RocksDB. It builds the LSM-tree that `db_bench fillrandom` would
produce, without running the flushes and compactions in between, and writes only the final tree. The
output is a regular RocksDB database.

## Related Paper

For the detailed description, please refer to the paper:

**Fast-Forwarding LSM-Tree Dataset Loading for Fast and Realistic Benchmarking**, Donghyun Ko, Minwoo Ahn, Minjun Kim, Dongjoo Shin, Gaeul Kim, Euiseong Seo, Jinkyu Jeong.
*The 25th USENIX Conference on File and Storage Technologies (FAST '27)*, 2027.

## About Repository

This repository is a fork of RocksDB 10.10.1; its first commit holds the unmodified upstream tree.
F2Load runs as the `fillvirtual` benchmark of `db_bench`.

- `db/virtual_compaction/`: F2Load itself (vSSTs, virtual compaction and materialization).
- `build.sh`, `functional_test.sh`: build the binaries and check that they work.
- `fast27_ae/`: FAST '27 artifact evaluation: experiment scripts, baseline logs and `report.py`.

This README is both a guide to using F2Load and the guide for the FAST '27 artifact evaluation.
[Getting Started](#getting-started) is a short, quick functional check that builds F2Load and runs a
small test. [Detailed Instructions](#detailed-instructions) walks through the experiments that
reproduce the main claims of the paper.

## Getting Started

### 1. Requirements

> [!IMPORTANT]
> We provide a server with everything below already installed and the SSD array the experiments need
> (see Detailed Instructions, 1. Evaluation environment). For access, please refer to HotCRP; we would appreciate it if you request
> access there.

To use your own machine:

- Linux on x86-64. The paper used Ubuntu 20.04 and kernel 5.4. This artifact was also tested on Ubuntu 24.04 and kernel 6.8.
- GCC/G++ 11 or newer, `make`, `patch`, Python 3.8+, GNU `time` (`/usr/bin/time`) and `bc`.
- A file system on an NVMe SSD for the DBs. Getting Started needs about 30 GiB of free space.

```bash
$ sudo apt install build-essential g++-11 python3 time bc patch
```

### 2. Build

```bash
$ ./build.sh          # about 3 minutes
```

`build.sh` produces three binaries:

| Binary | Used for |
|---|---|
| `./db_bench` | F2Load (`fillvirtual`) |
| `build/rocksdb-10.10.1/db_bench` | stock RocksDB 10.10.1: baseline loads |
| `build/rocksdb-10.10.1-ycsb/db_bench` | stock RocksDB 10.10.1 whose `db_bench` also runs YCSB A–F |

### 3. Functional test

```bash
$ DB_ROOT=/path/on/an/ssd ./functional_test.sh      # about 3 minutes
```

`functional_test.sh` does the following:
1. Loads 10 GiB of 1 KB key-value pairs twice, once with baseline RocksDB and once with F2Load.
2. Runs YCSB C on both DBs for 60 seconds.
3. Prints loading time, device writes, the per-level LSM-tree shape and YCSB throughput side by side.
4. Ends with `PASS` when these checks hold:
   - both loads finished;
   - F2Load is faster and writes less;
   - both trees have the same levels, with the last level within 10%;
   - YCSB ran on both DBs.

Example output on the provided server:

```
                              baseline        F2Load
loading time (s)                  42.7           9.0   speedup 4.8x
device writes (GB)                37.5           8.1   reduction 78.5%
L1 files / MB                  4 / 246       3 / 146
L2 files / MB                30 / 2456     36 / 2514
L3 files / MB                79 / 4696     86 / 5011
workloadc (ops/s)              697,938       715,562   diff +2.5%

  [ok] both loads finished
  [ok] F2Load loads faster
  [ok] F2Load writes less to the device
  [ok] same non-empty levels
  [ok] L3 size within 10%
  [ok] workloadc ran on both DBs
PASS (logs: fast27_ae/results/ft_<timestamp>_*)
```

## Detailed Instructions

This section reproduces the main results of the FAST '27 paper. The artifact supports four claims
of the paper, each checked on 1 TB of 1 KB key-value pairs (C1 also on 2 TB and 4 TB).

Baseline RocksDB takes about 1.1 hours to load 1 TB on the provided server, 2.5 hours for 2 TB and
5.5 hours for 4 TB. Instead of rerunning it, the artifact ships the db_bench output of our baseline
runs on that server (`fast27_ae/baseline_logs/`: five loads per size, and YCSB A–F on each 1 TB DB).
Evaluators run only F2Load, and `fast27_ae/report.py` puts their runs next to these logs. The
baseline can still be rerun with `fast27_ae/load_baseline.sh`.

| Claim | Paper | Experiment | Time |
|---|---|---|---|
| **C1. Loading speed.** F2Load loads the dataset many times faster than baseline RocksDB. | §5.2 *Loading Performance*, Figure 8 | `run_c1.sh` | 20 min |
| **C2. Fidelity.** YCSB A–F behave the same on F2Load and baseline DBs. | §5.3 *Fidelity*, Figure 11 | `run_c2.sh` | 4 h |
| **C3. Exact key preservation.** With exact key preservation on, the F2Load DB contains exactly the keys that were inserted. | §5.3 *Fidelity*, Figure 12 | `run_c3.sh` | 1 h |
| **C4. Memory overhead.** F2Load's peak memory during loading is under 0.5% of the dataset size. | §5.5 *Memory Overhead* | `run_c4.sh` | 3 min |

`fast27_ae/report.py` prints the results of all four claims next to the baseline logs.

Not covered: the 8 TB and 91 B points of Figure 8, the disk-write reduction of §5.2, Figure 9 (time
breakdown), Figure 10 (tree shape), Figure 13 (other loading configurations), Figure 14 (KMV sample
count) and Figure 15 (Pebble port).

### 1. Evaluation environment

The paper's experiments ran on a server inside an industry partner's internal network, which cannot
be opened to external users. For the evaluation, we provide SSH access to a server in our lab that we
configured to be as close as possible to it. Absolute numbers on this server differ from those in the
paper, because the CPU, memory and SSD array differ. The claims, however, are ratios between baseline
RocksDB and F2Load on the same machine, and their trends hold on this server: the sections below list the values
we measured on it. The baseline logs in `fast27_ae/baseline_logs/` also come from this server.

| Component | Paper | Provided server |
|---|---|---|
| Processor | Intel Xeon Gold 6336Y × 2, 48 cores | Intel Xeon Gold 6426Y × 2, 32 cores (SMT off) |
| Memory | 1 TB DRAM | 512 GB DRAM |
| SSD | 31 × Samsung PM9A3, RAID-0 | 16 × FADU Delta E1.S NVMe, RAID-0 (60 TB) |
| Threads | 48 | 32 (loading and YCSB clients) |
| OS | Ubuntu 20.04, kernel 5.4 | Ubuntu 24.04, kernel 6.8 |

**Note**: On another machine, rerun the baseline with `fast27_ae/load_baseline.sh` and
`fast27_ae/run_ycsb.py` instead of using the baseline logs.

### 2. Loading

Every experiment starts from these loads. `DB_ROOT` must be a directory on the SSD under test.

```bash
$ DB_ROOT=/path/on/the/ssd RUN_ID=base_1t GIB=1000 fast27_ae/load_baseline.sh
$ DB_ROOT=/path/on/the/ssd RUN_ID=f2_1t   GIB=1000 fast27_ae/load_f2load.sh
```

Both loaders use the configuration in §5.1 of the paper:
- 1 KB pairs (24 B keys, 1000 B values).
- No compression, 64 MiB write buffers and SSTs, leveled compaction with a 256 MiB L1 and ×10 per level.
- Direct I/O and 32 background jobs.

Each script's header lists its knobs.
- **Baseline** runs `fillrandom`, then flushes and waits until no compaction is pending.
- **F2Load** runs in two phases. The loading time is phase 1, as in the paper; phase 2 is logged separately.
  1. `fillvirtual` builds and materializes the tree.
  2. Stock RocksDB opens the result and confirms that no compaction is pending.

Logs, `manifest.txt` and per-second disk/CPU samples (`sysmon.tsv`) go to `fast27_ae/results/<RUN_ID>`.

### 3. C1. Loading speed (about 20 minutes)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_c1.sh
$ fast27_ae/report.py
```

`run_c1.sh` loads 1 TB, 2 TB and 4 TB with F2Load and deletes each DB right after its load. It needs
about 4.5 TB of free space. `report.py` compares the loading times with the five baseline loads of
each size in `fast27_ae/baseline_logs/`. F2Load's loading time is phase 1 (see 2. Loading).

Expected on the provided server: baseline about 4,000 s, 9,100 s and 19,800 s; F2Load about 110 s,
250 s and 700 s (about 36×, 36× and 28×).

### 4. C2. Fidelity (about 4 hours)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_c2.sh
$ fast27_ae/report.py
```

`run_c2.sh` repeats five times: load 1 TB with F2Load, run YCSB A–F on the DB for 300 seconds each,
then delete the DB. One repetition takes about 50 minutes and needs about 1.1 TB of free space.
`REPS=1` runs a single repetition, and finished repetitions are skipped when the script is rerun.
`report.py` compares each workload's throughput, filter checks per read and positive lookups (reads
of existing keys) with the YCSB runs on the five baseline DBs.

Expected: throughput within about 2%, and filter checks and positive lookups close to the baseline
except on YCSB C.

**Note**: In the default mode, F2Load's key set is not exactly the ingested one (§4.3 of the paper),
so YCSB C, whose reads are skewed toward a few hot keys, can show a different positive lookup rate.
C3 covers the mode that preserves the exact key set.

### 5. C3. Exact key preservation (about 1 hour)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_c3.sh
$ fast27_ae/report.py
```

`run_c3.sh` repeats five times: load 1 TB with F2Load with exact key preservation on
(`EXACT_MEMBERSHIP=1`), check the key set, run YCSB C for 300 seconds, then delete the DB.

The key-set check (`build/f2load_keyset_check`) rebuilds the keys that db_bench `fillrandom` ingests
from its seed and scans the DB. It prints how many ingested keys the DB holds (`recovered_pct`) and
how many DB keys were never ingested (`extra`).

Expected: `recovered_pct` 100% and `extra` 0 (the paper reports 99.61%; a later fix makes the mode
recover every key); YCSB C positive lookups within 0.3 percentage points of the baseline.

### 6. C4. Memory overhead (about 3 minutes)

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_c4.sh
$ fast27_ae/report.py
```

`run_c4.sh` loads 1 TB with F2Load and deletes the DB. `report.py` prints F2Load's peak RSS during
loading as a fraction of the dataset size.

Expected: about 0.5 GB, 0.05% of the dataset (paper: 0.12% with 1 KB pairs and 0.47% with 100 B pairs).

## Notes for Evaluators

- **Destructive operations.** The scripts write only under `DB_ROOT` and `fast27_ae/results`.
  - `load_*.sh` refuse to overwrite an existing DB directory.
  - `functional_test.sh` deletes the DBs it created when it finishes; set `KEEP=1` to keep them.
  - `run_*.sh` delete each F2Load DB after measuring it; set `KEEP=1` to keep them.
  - Nothing is ever formatted or trimmed.
