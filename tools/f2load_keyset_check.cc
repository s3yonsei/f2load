// Compares the key set of a loaded DB with the keys a db_bench fillrandom load ingests.
//
//   f2load_keyset_check --db PATH --num N [--key-size 24] [--seed 12345678] [--threads 32]
//
// fillrandom with --threads=1 draws from std::mt19937_64 seeded with seed + 1: per operation one
// value picks the key generator and the next one, modulo num, is the key id. Keys are the id in
// 8 big-endian bytes padded with '0' to key-size. The tool rebuilds that ingested set as a bitmap,
// scans the DB read-only and prints how many ingested keys the DB holds ("recovered") and how many
// DB keys were never ingested ("extra"). Only the public RocksDB API is used.
#include <atomic>
#include <cinttypes>
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "rocksdb/db.h"
#include "rocksdb/options.h"

namespace {
std::string Arg(int argc, char** argv, const char* name, const char* fallback) {
  for (int i = 1; i + 1 < argc; i += 2)
    if (std::strcmp(argv[i], name) == 0) return argv[i + 1];
  if (fallback == nullptr) throw std::runtime_error(std::string("missing ") + name);
  return fallback;
}

std::string KeyOf(uint64_t id, size_t key_size) {
  std::string k(key_size, '0');
  for (int i = 0; i < 8; i++) k[i] = static_cast<char>((id >> ((7 - i) * 8)) & 0xff);
  return k;
}
}  // namespace

int main(int argc, char** argv) {
  try {
    const std::string db_path = Arg(argc, argv, "--db", nullptr);
    const uint64_t num = std::stoull(Arg(argc, argv, "--num", nullptr));
    const size_t key_size = std::stoul(Arg(argc, argv, "--key-size", "24"));
    const uint64_t seed = std::stoull(Arg(argc, argv, "--seed", "12345678"));
    const int threads = std::stoi(Arg(argc, argv, "--threads", "32"));
    if (key_size < 8 || num == 0 || threads < 1) throw std::runtime_error("bad arguments");

    // Ingested set, drawn exactly as fillrandom's single writer thread does.
    std::vector<uint64_t> ingested((num + 63) / 64, 0);
    std::mt19937_64 stream(seed + 1);
    for (uint64_t i = 0; i < num; i++) {
      stream();
      const uint64_t id = stream() % num;
      ingested[id >> 6] |= uint64_t{1} << (id & 63);
    }
    uint64_t ingested_unique = 0;
    for (uint64_t w : ingested) ingested_unique += __builtin_popcountll(w);

    rocksdb::Options options;
    options.use_direct_reads = true;
    options.max_open_files = -1;
    rocksdb::DB* raw = nullptr;
    rocksdb::Status s = rocksdb::DB::OpenForReadOnly(options, db_path, &raw);
    if (!s.ok()) throw std::runtime_error("open: " + s.ToString());
    std::unique_ptr<rocksdb::DB> db(raw);

    // Scan disjoint key-id ranges in parallel.
    std::atomic<uint64_t> db_keys{0}, recovered{0}, extra{0}, malformed{0};
    std::atomic<bool> failed{false};
    std::vector<std::thread> workers;
    for (int t = 0; t < threads; t++) {
      workers.emplace_back([&, t]() {
        const uint64_t lo = num / threads * t;
        const uint64_t hi = t + 1 == threads ? num : num / threads * (t + 1);
        const std::string lo_key = KeyOf(lo, key_size), hi_key = KeyOf(hi, key_size);
        rocksdb::Slice upper(hi_key);
        rocksdb::ReadOptions ro;
        ro.fill_cache = false;
        ro.readahead_size = 4 << 20;
        if (t + 1 < threads) ro.iterate_upper_bound = &upper;
        std::unique_ptr<rocksdb::Iterator> it(db->NewIterator(ro));
        uint64_t n = 0, r = 0, x = 0, bad = 0;
        for (it->Seek(t == 0 ? rocksdb::Slice() : rocksdb::Slice(lo_key)); it->Valid(); it->Next()) {
          const rocksdb::Slice k = it->key();
          n++;
          uint64_t id = 0;
          bool ok = k.size() == key_size;
          for (size_t i = 0; ok && i < 8; i++) id = (id << 8) | static_cast<unsigned char>(k[i]);
          for (size_t i = 8; ok && i < key_size; i++) ok = k[i] == '0';
          if (!ok || id >= num) { bad++; continue; }
          if (ingested[id >> 6] >> (id & 63) & 1) r++; else x++;
        }
        if (!it->status().ok()) failed = true;
        db_keys += n; recovered += r; extra += x; malformed += bad;
      });
    }
    for (auto& w : workers) w.join();
    if (failed) throw std::runtime_error("iterator error");

    std::printf("ingested_unique=%" PRIu64 "\ndb_keys=%" PRIu64 "\nrecovered=%" PRIu64
                "\nrecovered_pct=%.4f\nextra=%" PRIu64 "\nmalformed=%" PRIu64 "\n",
                ingested_unique, db_keys.load(), recovered.load(),
                100.0 * recovered.load() / ingested_unique, extra.load(), malformed.load());
    return 0;
  } catch (const std::exception& e) {
    std::fprintf(stderr, "f2load_keyset_check: %s\n", e.what());
    return 1;
  }
}
