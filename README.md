# F2Load

F2Load builds the LSM-tree that RocksDB would produce after a long random-insert load, without running
the I/O of flushes and compactions. Flushes and compactions run on virtual SSTs (vSSTs): metadata that
models each sorted run with piecewise linear regression (PLR) and estimates distinct keys with KMV
sketches. Only the final tree is written to the device. Then stock RocksDB 10.10.1 opens it and serves
benchmarks as usual.

## Related Paper

*Fast-Forwarding LSM-Tree Dataset Loading for Fast and Realistic Benchmarking*, FAST '27.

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
| `fast27_ae/` | FAST '27 artifact evaluation: scripts and [instructions](fast27_ae/README.md) |
| `README.rocksdb.md` | upstream RocksDB README |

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
works, not the paper's numbers. To reproduce the paper's results, see [fast27_ae/README.md](fast27_ae/README.md).
