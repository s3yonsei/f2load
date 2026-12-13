// Export a DB's live key set as a VLOADTR1 trace in ascending key order, one record per distinct key.
//
// Fig 3's fillseq inserts exactly fillrandom's unique keys once each in sorted order (the earlier
// fillseq_sparse protocol, rebuilt on RocksDB 10.10.1). This opens the baseline DB read-only, walks it
// with a keys-only iterator, decodes db_bench's key id (big-endian uint64 in the first 8 bytes), and
// writes the ids as a trace that db_bench baseload replays in order.
//
//   g++-11 -O2 -std=c++20 -I<rocksdb>/include export_keyset_trace.cc <rocksdb>/librocksdb.a <PLATFORM_LDFLAGS>
//   export_keyset_trace <db> <out.vload> <key_domain> [key_size=24] [value_size=1000]
#include <cinttypes>
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

#include "rocksdb/db.h"
#include "rocksdb/options.h"

namespace {
#pragma pack(push, 1)
struct Header {  // same layout as tools/generate_load_trace.py ("<8sIIQQQIIddQQQ")
  char magic[8];
  uint32_t version, header_size;
  uint64_t num_records, key_domain, unique_count;
  uint32_t key_size, value_size;
  double unique_ratio, zipf_alpha;
  uint64_t seed, flags, reserved;
};
#pragma pack(pop)
static_assert(sizeof(Header) == 88, "VLOADTR1 header is 88 bytes");
}  // namespace

int main(int argc, char** argv) {
  if (argc < 4) {
    fprintf(stderr, "usage: %s <db> <out.vload> <key_domain> [key_size] [value_size]\n", argv[0]);
    return 2;
  }
  const uint64_t domain = strtoull(argv[3], nullptr, 10);
  const uint32_t key_size = argc > 4 ? atoi(argv[4]) : 24, value_size = argc > 5 ? atoi(argv[5]) : 1000;

  rocksdb::Options opt;
  opt.use_direct_reads = true;
  rocksdb::DB* raw = nullptr;
  rocksdb::Status s = rocksdb::DB::OpenForReadOnly(opt, argv[1], &raw);
  if (!s.ok()) { fprintf(stderr, "open: %s\n", s.ToString().c_str()); return 1; }
  std::unique_ptr<rocksdb::DB> db(raw);

  FILE* f = fopen(argv[2], "wb");
  if (!f) { perror("out"); return 1; }
  Header h{};
  fwrite(&h, sizeof(h), 1, f);  // rewritten with the counts at the end

  rocksdb::ReadOptions ro;
  ro.fill_cache = false;
  ro.readahead_size = 8 << 20;
  ro.allow_unprepared_value = true;  // keys only: values are not loaded
  std::unique_ptr<rocksdb::Iterator> it(db->NewIterator(ro));
  std::vector<uint64_t> buf;
  buf.reserve(1 << 20);
  uint64_t n = 0, prev = 0, bad = 0;
  for (it->SeekToFirst(); it->Valid(); it->Next()) {
    rocksdb::Slice k = it->key();
    if (k.size() < 8) { bad++; continue; }
    uint64_t id = 0;
    for (int i = 0; i < 8; i++) id = (id << 8) | static_cast<unsigned char>(k[i]);
    if (id >= domain || (n > 0 && id <= prev)) { bad++; continue; }
    buf.push_back(id);  // little-endian on x86, as the trace expects
    prev = id;
    n++;
    if (buf.size() == buf.capacity()) { fwrite(buf.data(), 8, buf.size(), f); buf.clear(); }
    if (n % 100000000 == 0) fprintf(stderr, "%" PRIu64 " keys\n", n);
  }
  if (!it->status().ok()) { fprintf(stderr, "iter: %s\n", it->status().ToString().c_str()); return 1; }
  fwrite(buf.data(), 8, buf.size(), f);

  memcpy(h.magic, "VLOADTR1", 8);
  h.version = 1; h.header_size = sizeof(Header);
  h.num_records = h.unique_count = n; h.key_domain = domain;
  h.key_size = key_size; h.value_size = value_size;
  h.unique_ratio = 1.0; h.zipf_alpha = 0.0; h.seed = 0; h.flags = 1;  // FLAG_EXACT_UNIQUE_COUNT
  fseek(f, 0, SEEK_SET);
  fwrite(&h, sizeof(h), 1, f);
  fclose(f);
  printf("{\"num_records\": %" PRIu64 ", \"key_domain\": %" PRIu64 ", \"skipped\": %" PRIu64 "}\n", n, domain, bad);
  return bad ? 3 : 0;
}
