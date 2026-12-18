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
reproduce the experiments of the paper. [Using F2Load](#using-f2load) explains how to load your own
datasets by running F2Load directly with `db_bench`, without the artifact scripts.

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
$ DB_ROOT=/mnt/kvafa/vcomp/ae ./functional_test.sh      # about 3 minutes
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

This section reproduces the experiments of the paper's evaluation (§5). Each row of the table below is one
figure. It states what the figure shows, names the script that reproduces it, and gives how long the
script takes on the provided server.

Each script runs in one of two ways. By default it runs only F2Load and takes the baseline results
from our runs on the provided server in `fast27_ae/baseline_logs/`. With `BASELINE=run` it also loads
and measures the baseline itself, which takes much longer. The 91 B 8 TB baseline of Figures 2 and 8 is the one
exception. It would take over a day to load, so it is never loaded, and `plot.py` projects it from
2 TB and 4 TB instead.

| Figure | Paper | Claims from the paper | Script | Time (default) | Time (`BASELINE=run`) |
|---|---|---|---|---|---|
| Figure 8 | §5.2 | F2Load loads much faster than the baseline at every dataset size (16.6–47.9× with 1 KB pairs, 24.3× with 91 B pairs at 8 TB). It also writes far less to disk (95–97% less with 1 KB pairs). | `run_fig08.sh` | 3 h | 2 days |
| Figure 9 | §5.2 | F2Load's virtual operations are far cheaper than the real ones. Registering a vSST is much faster than a flush (about 20×), and a virtual compaction much faster than a compaction (about 660×). | `run_fig09.sh` | 5 min | 1.2 h |
| Figures 10, 11 | §5.3 | F2Load builds nearly the same LSM-tree as the baseline (per-level sizes within about 1%, SST count within 2%). Workloads behave the same on both DBs (throughput within 1% under YCSB A–F and MixGraph except YCSB C, which is within 8%), and so do filter checks and positive lookups. | `run_fig10_11.sh` | 4 h | 14 h |
| Figure 12 | §5.3 | With exact key preservation, the DB holds almost exactly the inserted keys (99.6% of them, and no key that was never inserted). Positive lookups then match the baseline (within 0.6 percentage points). | `run_fig12.sh` | 1.5 h | with Figures 10, 11 |
| Figure 13 | §5.4 | F2Load follows the baseline across different loading configurations (YCSB C throughput within 8%, YCSB A throughput within 6% and compaction writes within 5%). | `run_fig13.sh` | 4 h per repetition | 30 h per repetition |
| Memory (no figure) | §5.5 | F2Load needs only a small fraction of the dataset size in memory (under 0.5%), and exact key preservation adds little to it (under 0.3%). | `run_memory.sh` | 20 min | 20 min |
| Figure 14 | §5.6 | A larger KMV sample budget makes the DB size more accurate but loading slower (from 512 to 2048 samples, the size deviation drops from 3.2% to 0.3% and loading becomes 4.7× slower). | `run_fig14.sh` | 40 min | 40 min |

### 1. Evaluation environment

The paper's experiments ran on a server inside an industry partner's internal network, which cannot
be opened to external users. For the evaluation, we provide SSH access to a server in our lab that we
configured to be as close as possible to it. Absolute numbers on the provided server differ from those
in the paper because of the hardware difference. However, the claims comparing baseline RocksDB and
F2Load hold on the provided server. The baseline logs in `fast27_ae/baseline_logs/` are also results
measured on the provided server.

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

Every script takes `DB_ROOT`, a directory on the SSD under test. On the provided server it is
`/mnt/kvafa/vcomp/ae`, on the SSD array. On another machine, use a directory on your own SSD instead. Run the
script, then draw the figure with `fast27_ae/plot.py`.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_fig08.sh
$ fast27_ae/plot.py fig08
```

The scripts never write into `DB_ROOT` itself. Each load gets its own directory under it, named
after the run, and the DB is created inside that directory. Key traces that some figures need are
also generated once and kept there. On the provided server, `/mnt/kvafa/vcomp/ae` looks like this.

```
/mnt/kvafa/vcomp/ae/
├── f2load_1kb_1tb_r1/f2load          F2Load DB (deleted once measured)
├── baseline_1kb_1tb_r1/baseline      baseline DB (only with BASELINE=run, kept)
├── f2load_1kb_1tb_r1_staging/        hard-linked copy of a DB while YCSB runs on it (removed afterwards)
└── traces/                           key traces for Figures 3 and 13
```

`plot.py` prints the numbers behind each figure as a table and writes the figure to
`fast27_ae/results/figures/`. It takes the baseline from your `BASELINE=run` runs when they exist and
from `fast27_ae/baseline_logs/` otherwise, and says which one it used. Without arguments it draws
every figure whose runs exist.

Each script's header lists its options. The common ones are these.
- `BASELINE=run` loads and measures the baseline too.
- `REPS` sets the number of repetitions where the paper repeats a measurement.
- `SCALE_PCT=1` shrinks every dataset to 1%, for a quick trial of a script.
- `KEEP=1` keeps the F2Load DBs too.

F2Load DBs are deleted right after they are measured, to leave space for the experiments that follow.
This costs little, because F2Load loads a DB again in seconds to minutes. With
`BASELINE=run`, the baseline DBs stay in `DB_ROOT`, and later scripts that need the same run use them
instead of loading again. All of them together take about 30 TB, so delete them when you are done.

A script that stops can be rerun. Finished loads and YCSB runs are skipped. Logs go to
`fast27_ae/results/<run>`, and YCSB results to `fast27_ae/results/ycsb/<run>`.

Each run is named after its loader, pair size, dataset size, any other setting and repetition, for
example `baseline_1kb_1tb_r1` (the baseline, 1 KB pairs, 1 TB, first repetition) or
`f2load_exact_1kb_1tb_uniq25_r1` (F2Load with exact key preservation, 25% key uniqueness). Scripts that need the same load use the same run, and its results are kept together.
`fast27_ae/baseline_logs/` uses the same names.

All loads use the configuration in §5.1 of the paper: no compression, 64 MiB write buffers and SSTs,
leveled compaction with a 256 MiB L1 and ×10 per level, direct I/O and 32 background jobs.
- **Baseline** (`fast27_ae/load_baseline.sh`) runs `fillrandom`, then flushes and waits until no compaction is pending.
- **F2Load** (`fast27_ae/load_f2load.sh`) runs `fillvirtual`, which builds the tree and writes it as SSTs.

YCSB and MixGraph (`fast27_ae/run_ycsb.py`) run for 300 seconds with 32 client threads and a block
cache of 50 GiB per TB of data, on a hard-linked copy of the DB.

### 3. Examples

Below are examples for six of the experiments, each with the command, the table `plot.py` prints
and the figure it draws. They were made on the provided server from the runs behind the paper, except
for the key set check of Figure 12, which comes from one run of its script. Your numbers should be close.

#### Figure 8

F2Load loads much faster than the baseline at every dataset size and writes far less to disk.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_fig08.sh
$ fast27_ae/plot.py fig08
```

```
== Figure 8 ==
  config       baseline min  F2Load min  speedup  baseline GB written  F2Load GB written  write reduction %  baseline source
  1 KB 500 GB          31.7        0.70     45.3                6,314                375               94.1             ours
  1 KB 1 TB            66.5        1.73     38.4               14,135                829               94.1             ours
  1 KB 2 TB           152.0        4.63     32.8               32,754              1,554               95.3             ours
  1 KB 4 TB           330.7       13.38     24.7               76,909              2,952               96.2             ours
  1 KB 8 TB           716.4       48.42     14.8              169,898              6,696               96.1             ours
  91 B 500 GB          83.5        2.49     33.5                7,224                402               94.4             ours
  91 B 1 TB           170.4        5.54     30.8               16,309                872               94.7             ours
  91 B 2 TB           342.4       11.68     29.3               36,999              1,632               95.6             ours
  91 B 4 TB           709.6       23.88     29.7               84,704              3,125               96.3             ours
  91 B 8 TB         1,470.4       74.03     19.9              193,918              7,135               96.3        projected
```

<img src="fast27_ae/examples/fig08.png" alt="Figure 8 example" width="70%">

#### Figure 9

F2Load's vSST registration and virtual compaction take a small fraction of the time of a flush and a compaction.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_fig09.sh
$ fast27_ae/plot.py fig09
```

```
== Figure 9 ==
  operation                                                                   stages (ms)  total ms
  baseline flush                        sort=25.38 SST build=63.45 write=79.31 other=9.78    177.92
  F2Load vSST registration                        sort=0.596 PLR fit=0.183 register=0.086     0.865
  baseline compaction        read=76.1 merge=192.8 SST build=163.5 write=410.3 other=50.5     893.2
  F2Load virtual compaction              merge=2.577 split=0.609 commit=3.467 other=0.963     7.615
  baseline source: ours
```

<img src="fast27_ae/examples/fig09.png" alt="Figure 9 example" width="70%">

#### Figures 10 and 11

F2Load builds nearly the same LSM-tree as the baseline, and workloads behave the same on both.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_fig10_11.sh
$ fast27_ae/plot.py fig10 fig11
```

```
== Figure 10 ==
  level       baseline GB  F2Load GB  diff %  baseline SSTs  F2Load SSTs
  L1                  0.2        0.2  -29.04              4            2
  L2                  2.5        2.4   -1.01             47           44
  L3                 25.0       25.0   -0.06            440          438
  L4                249.9      249.8   -0.06          4,119        4,218
  L5                489.7      492.5    0.57          8,875        8,913
  total SSTs                                         13,485       13,616
  baseline source: ours

== Figure 11 ==
  workload   base Kops/s  F2 Kops/s  diff %  base pos %  F2 pos %  base filt  F2 filt  base comp GB  F2 comp GB  runs
  workloada        681.3      672.8    -1.3       86.74     86.75      8.885    8.868         756.6       736.2   5/5
  workloadb        887.7      882.0    -0.6       83.26     83.29      4.025    4.039         134.2       131.3   5/5
  workloadc      1,130.0    1,135.8     0.5       60.29     63.31      3.441    3.347           0.0         0.0   5/5
  workloadd      1,877.9    1,895.0     0.9       91.44     91.18      1.064    0.985           0.0         0.0   5/5
  workloade         67.3       67.6     0.5           -         -          -        -           0.0         0.0   5/5
  workloadf        530.4      529.8    -0.1       86.28     86.32      5.874    5.885         718.4       712.4   5/5
  mixgraph         506.1      506.7     0.1       77.90     76.85      4.051    3.941          14.1        11.0   5/5
  baseline source: ours
```

<img src="fast27_ae/examples/fig10.png" alt="Figure 10 example" width="100%">
<img src="fast27_ae/examples/fig11.png" alt="Figure 11 example" width="100%">

#### Figure 12

With exact key preservation, the DB holds almost exactly the inserted keys, and positive lookups match the baseline.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_fig12.sh
$ fast27_ae/plot.py fig12
```

```
== Figure 12, key sets ==
  run                      recovered %  extra keys  load min
  f2load_exact_1kb_1tb_r1     100.0000           0      2.10

== Figure 12, workloads ==
  workload   base pos %  F2 pos %  diff pp  base Kops/s  F2 Kops/s  baseline source
  workloadc       60.29     60.29    -0.01      1,130.0    1,151.5             ours
  mixgraph        77.90     77.89    -0.00        506.1      516.6             ours
```

<img src="fast27_ae/examples/fig12.png" alt="Figure 12 example" width="100%">

#### Figure 13

F2Load follows the baseline across different loading configurations.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_fig13.sh
$ fast27_ae/plot.py fig13
```

```
== Figure 13 ==
  config      C tput diff %  C base pos %  C F2 pos %  A tput diff %  A comp diff %  runs  baseline source
  Reference             1.2          60.3        60.3           -0.1            2.6   5/5             ours
  91 B                  2.2          59.5        59.5            0.3           -3.1   5/5             ours
  10 KB                -0.1          64.4        64.4           -1.2            1.6   5/5             ours
  2 TB                  4.7          60.7        60.7            4.0            7.2   5/4             ours
  4 TB                  2.0          66.1        66.1           -2.8           -0.7   5/4             ours
  8 TB                  3.7          65.4        65.4            6.9            9.9   5/4             ours
  Uniq. 25%             3.6          25.6        25.6            1.0            2.6   5/5             ours
  Uniq. 50%            -2.1          48.6        48.6           -1.2           -0.4   5/5             ours
  Uniq. 100%            1.9         100.0        99.1           -0.2           -0.9   5/1             ours
  lz4                  -0.1          60.3        60.3           -0.3            0.7   5/5             ours
  256 MB×4              2.8          60.3        60.3            0.7            1.1   5/5             ours
  1024 MB×10            0.6          60.3        60.3           -1.4           -2.3   5/5             ours
```

<img src="fast27_ae/examples/fig13.png" alt="Figure 13 example" width="100%">

#### Memory

F2Load needs only a small fraction of the dataset size in memory.

```bash
$ DB_ROOT=/mnt/kvafa/vcomp/ae fast27_ae/run_memory.sh
$ fast27_ae/plot.py memory
```

```
== Memory (§5.5) ==
  pairs  exact keys  peak RSS GB  % of dataset
  1 KB          off         0.47         0.043
  1 KB           on         0.78         0.073
  91 B          off         1.69         0.158
  91 B           on         4.99         0.465
```

### 4. Motivation experiments

The measurements of §2 and §3 involve only the baseline and other loading methods, not F2Load. Their
scripts work the same way as those above.

| Figure | Paper | Claims from the paper | Script | Time (default) | Time (`BASELINE=run`) |
|---|---|---|---|---|---|
| Figure 2 | §2.2 | Loading through flushes and compactions takes hours and grows faster than the dataset size (about 2.2× per doubling). Smaller KV pairs and compression make it slower, and most of the compaction time goes to key merging and SST building rather than I/O. | `run_fig02.sh` | baseline logs only | 2.5 days |
| Figure 3 | §3.1 | Faster loading methods such as flush-only and fillseq (3.6× and 5.8× faster) leave a different tree, so workloads behave differently on them (YCSB C checks about 10K, 3.4 and 1 filters per lookup on flush-only, the baseline and fillseq, and YCSB A compaction writes drop by about half on fillseq). | `run_fig03.sh` | 3 h | 5 h |
| Figure 5 | §3.2 | The loading configuration changes the final tree, and with it the workload results (YCSB C filter checks vary by up to 73% and throughput by up to 169%). | `run_fig05.sh` | baseline logs only | 12 h |

## Notes for Evaluators

- **Destructive operations.** The scripts write only under `DB_ROOT` and `fast27_ae/results`.
  - `load_*.sh` refuse to overwrite an existing DB directory.
  - `functional_test.sh` deletes the DBs it created when it finishes; set `KEEP=1` to keep them.
  - `run_fig*.sh` and `run_memory.sh` delete each F2Load DB after measuring it (`KEEP=1` keeps them) and never delete a baseline DB.
  - Nothing is ever formatted or trimmed.

## Using F2Load

F2Load can also be used on its own, without the scripts in `fast27_ae/`. It is the `fillvirtual`
benchmark of `./db_bench`, so you load a dataset the way you would with `fillrandom`. Put
`fillvirtual` in place of `fillrandom` and add `--use_virtual_compaction=true`.

```bash
$ ./db_bench --benchmarks=fillvirtual,stats,levelstats --use_virtual_compaction=true \
    --db=/mnt/kvafa/vcomp/ae/mydb --num=4194304 --key_size=24 --value_size=1000 --compression_type=none
```

This loads 4 GiB of 1 KB key-value pairs in about a second on the provided server. F2Load reads the
same options that shape the tree under `fillrandom`, such as `--write_buffer_size`,
`--target_file_size_base`, `--max_bytes_for_level_base`, `--max_bytes_for_level_multiplier`,
`--num_levels`, `--compression_type` and `--bloom_bits`. With them it builds the tree that
`fillrandom` would leave, with the same keys.

The result is a regular RocksDB database, so any RocksDB 10.10.1 program can open it. For example,
stock `db_bench` runs a workload on it with `--use_existing_db=true`.

```bash
$ build/rocksdb-10.10.1/db_bench --benchmarks=readrandom --use_existing_db=true --reads=100000 \
    --db=/mnt/kvafa/vcomp/ae/mydb --num=4194304 --key_size=24 --value_size=1000
```

| Option | Default | What it does |
|---|---|---|
| `--use_virtual_compaction` | false | Turns on F2Load. `fillvirtual` needs it. |
| `--plr_error_bound` | 16 | Error bound of the piecewise linear model that describes the keys of each vSST. |
| `--vcomp_exact_membership` | true | Records the ingested keys in a bitmap, so the DB holds exactly the keys that were inserted. It costs two bits per key id. |
| `--vcomp_exact_membership_max_mb` | 4096 | Memory limit for that bitmap. `fillvirtual` stops before loading if the dataset needs more. |
| `--load_trace_file` | none | Loads the keys of a key trace instead of random keys, for example skewed keys or keys with a given uniqueness. `tools/generate_load_trace.py` makes such traces. |
| `--memtable_flush_size` | 64 | Size in MB at which a virtual flush turns the memtable into a vSST. Keep it equal to `--write_buffer_size`. |
| `--vcomp_materialize_workers` | 48 | Threads that write the final SSTs. 0 uses one per hardware thread. |
| `--vcomp_kmv_samples` | 512 | KMV samples per vSST, used to estimate how many keys remain after a merge. More samples make the DB size more accurate and loading slower (Figure 14). |
| `--vcomp_kmv_range_buckets` | 8 | Number of key ranges the KMV samples are split into. |
