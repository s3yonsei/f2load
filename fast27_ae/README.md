# FAST '27 Artifact Evaluation

## Contents
1. [Introduction](#1-introduction)
2. [Artifact components](#2-artifact-components)
3. [Configurations](#3-configurations)
4. [Getting Started Instructions](#4-getting-started-instructions)
5. [Detailed Instructions](#5-detailed-instructions)
6. [Notes for evaluators](#6-notes-for-evaluators)

## 1. Introduction

This directory reproduces the experimental results of the FAST '27 paper *Fast-Forwarding LSM-Tree
Dataset Loading for Fast and Realistic Benchmarking*.

*(to be added: one row per claim with its figure, script, expected values and runtime)*

## 2. Artifact components

| Path | Contents |
|---|---|
| `load_baseline.sh` | baseline load with stock RocksDB |
| `load_f2load.sh` | F2Load load |
| `run_ycsb.py` | YCSB A–F on loaded DBs |
| `compare_loads.py` | baseline vs. F2Load comparison of one dataset |
| `lib/` | disk/CPU sampling (`sysmon.py`) and DB staging helpers (`dbutil.py`) |
| `patches/` | YCSB A–F workloads for `db_bench` of stock RocksDB 10.10.1 |

## 3. Configurations

| Component | Specification |
|---|---|
| Processor | Intel Xeon Gold 6336Y × 2, 48 physical cores |
| Memory | 1 TB DRAM |
| SSD | 31 × Samsung PM9A3 in RAID-0 |
| OS | Ubuntu 20.04, kernel 5.4 |

Absolute times depend on the CPU and the SSD array. The claims are stated as ratios between baseline
and F2Load on the same machine.

## 4. Getting Started Instructions

Build the binaries and run the kick-the-tires check as described in
[Getting Started](../README.md#getting-started). It ends with `PASS` when everything works.

## 5. Detailed Instructions

### 5-1. Loading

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

### 5-2. Benchmarks on loaded DBs

```bash
fast27_ae/run_ycsb.py --run-id ycsb_1t --db-root /path/on/the/ssd \
    --dbs base_1t/baseline:1000,f2_1t/f2load:1000 --workloads abcdef --duration 300 --cache-gib 50
```

- Each cell runs on a copy of the DB whose SSTs are hard-linked, so the loaded DBs stay unchanged and can be reused.
- Results go to `fast27_ae/results/<run-id>/<db>__<workload>/result.json`. They include throughput, latency percentiles, filter probes, positive lookups and compaction I/O.

### 5-3. Claims and the experiments behind them

*(to be added: per-figure scripts with expected values, runtime and output)*

## 6. Notes for evaluators

- **Destructive operations.** The scripts write only under `DB_ROOT` and `fast27_ae/results`.
  - `load_*.sh` refuse to overwrite an existing DB directory.
  - `kick_the_tires.sh` deletes the DBs it created when it finishes; set `KEEP=1` to keep them.
  - Nothing is ever formatted or trimmed.
