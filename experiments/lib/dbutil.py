"""Shared db_bench options and DB staging helpers for the experiment runners."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import time

# db_bench options shared by every load and read run (the paper's configuration).
BASE = dict(
    statistics=1, stats_interval_seconds=60, stats_per_interval=1,
    report_interval_seconds=1, enable_index_compression=False, bloom_bits=10,
    disable_wal=True, max_background_jobs=48, subcompactions=1,
    write_buffer_size=67108864, max_write_buffer_number=16,
    min_write_buffer_number_to_merge=1, batch_size=1, threads=1,
    memtablerep='vector', allow_concurrent_memtable_write=True, seed=12345678,
    use_direct_reads=True, use_direct_io_for_flush_and_compaction=True,
    compression_type='none', format_version=7, target_file_size_base=67108864,
    compaction_style=0, compaction_pri=3, num_levels=7,
    level_compaction_dynamic_level_bytes=False, max_bytes_for_level_base=268435456,
    max_bytes_for_level_multiplier=10, level0_file_num_compaction_trigger=4,
    level0_slowdown_writes_trigger=20, level0_stop_writes_trigger=36,
    soft_pending_compaction_bytes_limit=68719476736,
    hard_pending_compaction_bytes_limit=137438953472,
    disable_auto_compactions=False,
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def value_text(v):
    return str(v).lower() if isinstance(v, bool) else str(v)


def command(binary, options):
    return [str(binary)] + ['--{}={}'.format(k, value_text(v)) for k, v in options.items()]


def db_identity(db):
    """Hashes of the metadata files and (inode, size, mtime) of every SST."""
    metadata, ssts = {}, {}
    for f in sorted(Path(db).iterdir()):
        if f.name in ('CURRENT', 'IDENTITY') or f.name.startswith(('MANIFEST-', 'OPTIONS-')):
            metadata[f.name] = sha(f)
        elif f.suffix == '.sst':
            s = f.stat()
            ssts[f.name] = [s.st_ino, s.st_size, s.st_mtime_ns]
    return dict(metadata=metadata, ssts=ssts)


def stage_db(src, dst):
    """Make a working copy of src at dst: SSTs are hard-linked, other files copied.
    RocksDB never modifies an SST in place, so the source DB stays intact."""
    src, dst = Path(src), Path(dst)
    require(not dst.exists(), 'staging destination exists: ' + str(dst))
    require((src / 'CURRENT').is_file(), 'missing source CURRENT: ' + str(src))
    before = db_identity(src)
    require(before['ssts'], 'source has no SSTs')
    dst.mkdir(parents=True)
    for f in src.iterdir():
        if f.is_file() and f.name not in ('LOG', 'LOCK') and not f.name.startswith('LOG.old.'):
            if f.suffix in ('.sst', '.blob'):
                os.link(str(f), str(dst / f.name))
            else:
                shutil.copy2(str(f), str(dst / f.name))
    require(db_identity(dst) == before, 'staged DB metadata/inode mismatch')
    return before


def deep_copy_db(src, dst, workers=48):
    """Like stage_db, but copies the SSTs (in parallel) instead of linking them.
    Returns (source identity, copy seconds)."""
    src, dst = Path(src), Path(dst)
    require(not dst.exists(), 'staging destination exists: ' + str(dst))
    require((src / 'CURRENT').is_file(), 'missing source CURRENT: ' + str(src))
    before = db_identity(src)
    require(before['ssts'], 'source has no SSTs')
    dst.mkdir(parents=True)
    big, small = [], []
    for f in src.iterdir():
        if f.is_file() and f.name not in ('LOG', 'LOCK') and not f.name.startswith('LOG.old.'):
            (big if f.suffix in ('.sst', '.blob') else small).append(f)
    for f in small:
        shutil.copy2(str(f), str(dst / f.name))
    t0 = time.time()
    lst = '\0'.join(str(f) for f in big).encode()
    subprocess.run(['xargs', '-0', '-P', str(workers), '-I{}', 'cp', '{}', str(dst) + '/'], input=lst, check=True)
    subprocess.run(['sync'], check=False)
    secs = time.time() - t0
    want = {f.name: f.stat().st_size for f in big}
    got = {f.name: f.stat().st_size for f in dst.iterdir() if f.suffix in ('.sst', '.blob')}
    require(want == got, 'deep copy size/name mismatch')
    return before, secs
