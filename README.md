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
- `fast27_ae/`: FAST '27 artifact evaluation: experiment scripts, baseline logs and `plot.py`.

This README is both a guide to using F2Load and the guide for the FAST '27 artifact evaluation.
[Getting Started](#getting-started) is a short, quick functional check that builds F2Load and runs a
small test. [Detailed Instructions](#detailed-instructions) walks through the experiments that
reproduce the experiments of the paper.

## Getting Started

### 1. Requirements

> [!IMPORTANT]
> We provide a server with everything below already installed and the SSD array the experiments need
> (see Detailed Instructions, 1. Evaluation environment). For access, please refer to HotCRP; we would appreciate it if you request
> access there.

To use your own machine:

- Linux on x86-64. The paper used Ubuntu 20.04 and kernel 5.4. This artifact was also tested on Ubuntu 24.04 and kernel 6.8.
- GCC/G++ 11 or newer, `make`, `patch`, Python 3.8+ with matplotlib, GNU `time` (`/usr/bin/time`) and `bc`.
- A file system on an NVMe SSD for the DBs. Getting Started needs about 30 GiB of free space, and
  the experiments up to 9 TB.

```bash
$ sudo apt install build-essential g++-11 python3 python3-matplotlib time bc patch
```

### 2. Build

```bash
$ ./build.sh          # about 3 minutes
```

`build.sh` produces these binaries:

| Binary | Used for |
|---|---|
| `./db_bench` | F2Load (`fillvirtual`) |
| `build/rocksdb-10.10.1/db_bench` | stock RocksDB 10.10.1: baseline loads |
| `build/rocksdb-10.10.1-ycsb/db_bench` | stock RocksDB 10.10.1 whose `db_bench` also runs YCSB A–F |
| `build/rocksdb-10.10.1-profile/db_bench` | stock RocksDB 10.10.1 with timers for each flush and compaction stage (Figures 2c and 9) |
| `build/f2load_keyset_check` | compares a DB's keys with the keys `fillrandom` inserts (Figure 12) |
| `build/fillseq_trace` | the key trace of the fillseq load (Figure 3) |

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

This section reproduces the experiments of the paper's evaluation (§5). The table lists each figure, or
the numbers when the result has no figure, with the section where it appears, the claim it supports,
the script that runs it and how long it takes on the provided server. The measurements of the
motivation sections (§2 and §3) are covered at the end, in
[3. Motivation experiments](#3-motivation-experiments).

Each script runs in one of two ways. By default it runs only F2Load and takes the baseline results
from our runs on the provided server in `fast27_ae/baseline_logs/`. With `BASELINE=run` it also loads
and measures the baseline itself, which takes much longer.

| Figure | Paper | Claim | Script | Time (default) | Time (`BASELINE=run`) |
|---|---|---|---|---|---|
| Figure 8 | §5.2 | F2Load loads 16.6–47.9× faster than the baseline with 1 KB pairs (13.3 hours to 48 minutes at 8 TB) and 24.3× faster with 91 B pairs at 8 TB. With 1 KB pairs it also writes 95–97% less to disk, and `run_fig08.sh` prints the bytes each load writes. | `run_fig08.sh` | 3 h | 4 days |
| Figure 9 | §5.2 | Registering a vSST takes 4.94 ms against 96.9 ms for a flush, and a virtual compaction 1.02 ms against 676.7 ms for a compaction. | `run_fig09.sh` | 5 min | 1.2 h |
| Figures 10, 11 | §5.3 | F2Load's per-level sizes are within about 1% of the baseline's and its SST count within 2%. Under YCSB A–F and MixGraph, throughput differs by less than 1% except on YCSB C (up to 8%). On A, B, D and F, filter checks differ by less than 3% and positive lookups by less than 0.1 percentage points. | `run_fig10_11.sh` | 4 h | 14 h |
| Figure 12 | §5.3 | Exact key preservation recovers 99.61% of the ingested keys and never creates a key that was not inserted. Positive lookups match the baseline within 0.3 percentage points on YCSB C and 0.6 on MixGraph. | `run_fig12.sh` | 1.5 h | with Figures 10, 11 |
| Figure 13 | §5.4 | Across ten loading configurations, F2Load follows the baseline. YCSB C throughput stays within 8%, YCSB A throughput within 6% and compaction writes within 5%. | `run_fig13.sh` | 4 h per repetition | 30 h per repetition |
| Memory (no figure) | §5.5 | F2Load's peak memory is 0.12% of the dataset size with 1 KB pairs and 0.47% with 100 B pairs. The exact key preservation bitmaps add 0.02% and 0.27% with 1 KB and 91 B pairs. | `run_memory.sh` | 20 min | 20 min |
| Figure 14 | §5.6 | Raising the KMV sample budget from 512 to 2048 lowers the DB size deviation from 3.2% to 0.3% but makes loading 4.7× slower. | `run_fig14.sh` | 40 min | 40 min |

### 1. Evaluation environment

The paper's experiments ran on a server inside an industry partner's internal network, which cannot
be opened to external users. For the evaluation, we provide SSH access to a server in our lab that we
configured to be as close as possible to it. Absolute numbers on this server differ from those in the
paper, because the CPU, memory and SSD array differ. The claims, however, are ratios between baseline
RocksDB and F2Load on the same machine, and their trends hold on this server. The baseline logs in
`fast27_ae/baseline_logs/` also come from this server.

| Component | Paper | Provided server |
|---|---|---|
| Processor | Intel Xeon Gold 6336Y × 2, 48 cores | Intel Xeon Gold 6426Y × 2, 32 cores (SMT off) |
| Memory | 1 TB DRAM | 512 GB DRAM |
| SSD | 31 × Samsung PM9A3, RAID-0 | 16 × FADU Delta E1.S NVMe, RAID-0 (60 TB) |
| Threads | 48 | 32 (loading and YCSB clients) |
| OS | Ubuntu 20.04, kernel 5.4 | Ubuntu 24.04, kernel 6.8 |

**Note**: The baseline logs are only comparable to F2Load runs on the provided server. On another
machine, run each script with `BASELINE=run`.

### 2. Running an experiment

Every script takes `DB_ROOT`, a directory on the SSD under test, and deletes each DB right after
measuring it. Run it, then draw the figure with `fast27_ae/plot.py`.

```bash
$ DB_ROOT=/path/on/the/ssd fast27_ae/run_fig08.sh
$ fast27_ae/plot.py fig08
```

`plot.py` prints the numbers of each figure next to the paper's, and writes the figure to
`fast27_ae/results/figures/`. It takes the baseline from your `BASELINE=run` runs when they exist and
from `fast27_ae/baseline_logs/` otherwise, and says which one it used. Without arguments it draws
every figure whose runs exist.

Each script's header lists its options. The common ones are these.
- `BASELINE=run` loads and measures the baseline too.
- `REPS` sets the number of repetitions where the paper repeats a measurement.
- `SCALE_PCT=1` shrinks every dataset to 1%, for a quick trial of a script.
- `KEEP=1` keeps the DBs instead of deleting them.

A script that stops can be rerun. Finished loads and YCSB runs are skipped. Logs go to
`fast27_ae/results/<run>`, and YCSB results to `fast27_ae/results/ycsb/<run>`.

Each run is named after its loader, configuration and repetition, for example `base_1k_1t_r1` (the
baseline, 1 KB pairs, 1 TB, first repetition) or `f2x_u25_r1` (F2Load with exact key preservation,
25% key uniqueness). Scripts that need the same load use the same run, and its results are kept together.
`fast27_ae/baseline_logs/` uses the same names, and its `SOURCES.tsv` lists
the original run behind each.

All loads use the configuration in §5.1 of the paper: no compression, 64 MiB write buffers and SSTs,
leveled compaction with a 256 MiB L1 and ×10 per level, direct I/O and 32 background jobs.
- **Baseline** (`fast27_ae/load_baseline.sh`) runs `fillrandom`, then flushes and waits until no compaction is pending.
- **F2Load** (`fast27_ae/load_f2load.sh`) runs in two phases. The loading time is phase 1, as in the paper.
  1. `fillvirtual` builds and materializes the tree.
  2. Stock RocksDB opens the result and confirms that no compaction is pending.

YCSB and MixGraph (`fast27_ae/run_ycsb.py`) run for 300 seconds with 32 client threads and a block
cache of 50 GiB per TB of data, on a hard-linked copy of the DB.

### 3. Motivation experiments

The measurements of §2 and §3 involve only the baseline and other loading methods, not F2Load. Their
scripts work the same way as those above.

| Figure | Paper | Claim | Script | Time (default) | Time (`BASELINE=run`) |
|---|---|---|---|---|---|
| Figure 2 | §2.2 | Loading through flushes and compactions takes hours and grows about 2.2× per doubling of the dataset size. Smaller KV pairs and compression make it slower, and key merging and SST building take more of the compaction time than I/O. | `run_fig02.sh` | baseline logs only | 4 days |
| Figure 3 | §3.1 | Flush-only and fillseq load 3.6× and 5.8× faster than the baseline but leave a different tree. A YCSB C lookup checks about 10K, 3.4 and 1 filters on flush-only, the baseline and fillseq, and YCSB A writes 440 GB by compaction on fillseq against 812 GB on the baseline. | `run_fig03.sh` | 3 h | 5 h |
| Figure 5 | §3.2 | The loading configuration changes the final tree. Across configurations, YCSB C filter checks per lookup vary by up to 73% and throughput by up to 169%. | `run_fig05.sh` | baseline logs only | 12 h |

## Notes for Evaluators

- **Destructive operations.** The scripts write only under `DB_ROOT` and `fast27_ae/results`.
  - `load_*.sh` refuse to overwrite an existing DB directory.
  - `functional_test.sh` deletes the DBs it created when it finishes; set `KEEP=1` to keep them.
  - `run_fig*.sh` and `run_memory.sh` delete each DB after measuring it; set `KEEP=1` to keep them.
  - Nothing is ever formatted or trimmed.
