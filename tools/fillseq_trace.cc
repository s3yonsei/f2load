// Writes the key set of a db_bench fillrandom load as a VLOADTR1 trace in ascending key order, one
// record per distinct key. db_bench baseload replays it, which inserts exactly the keys fillrandom
// would leave in the DB, each once, in sorted order (the fillseq alternative of the paper, §3.1).
//
//   fillseq_trace --out PATH --num N [--key-size 24] [--value-size 1000] [--seed 12345678]
//
// The key ids are drawn as in tools/f2load_keyset_check.cc: std::mt19937_64 seeded with seed + 1,
// one draw skipped per operation, the next one modulo num. No RocksDB dependency:
//   g++ -O2 -std=c++17 tools/fillseq_trace.cc -o build/fillseq_trace
#include <cinttypes>
#include <cstdio>
#include <cstring>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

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

std::string Arg(int argc, char** argv, const char* name, const char* fallback) {
  for (int i = 1; i + 1 < argc; i += 2)
    if (std::strcmp(argv[i], name) == 0) return argv[i + 1];
  if (fallback == nullptr) throw std::runtime_error(std::string("missing ") + name);
  return fallback;
}
}  // namespace

int main(int argc, char** argv) {
  try {
    const std::string out = Arg(argc, argv, "--out", nullptr);
    const uint64_t num = std::stoull(Arg(argc, argv, "--num", nullptr));
    const uint32_t key_size = std::stoul(Arg(argc, argv, "--key-size", "24"));
    const uint32_t value_size = std::stoul(Arg(argc, argv, "--value-size", "1000"));
    const uint64_t seed = std::stoull(Arg(argc, argv, "--seed", "12345678"));
    if (num == 0) throw std::runtime_error("bad --num");

    std::vector<uint64_t> ingested((num + 63) / 64, 0);
    std::mt19937_64 stream(seed + 1);
    for (uint64_t i = 0; i < num; i++) {
      stream();
      const uint64_t id = stream() % num;
      ingested[id >> 6] |= uint64_t{1} << (id & 63);
    }

    FILE* f = fopen(out.c_str(), "wb");
    if (!f) throw std::runtime_error("cannot open " + out);
    Header h{};
    fwrite(&h, sizeof(h), 1, f);  // rewritten with the counts at the end
    std::vector<uint64_t> buf;
    buf.reserve(1 << 20);
    uint64_t n = 0;
    for (uint64_t w = 0; w < ingested.size(); w++) {
      for (uint64_t bits = ingested[w]; bits; bits &= bits - 1) {
        buf.push_back(w * 64 + __builtin_ctzll(bits));  // little-endian on x86, as the trace expects
        n++;
        if (buf.size() == buf.capacity()) { fwrite(buf.data(), 8, buf.size(), f); buf.clear(); }
      }
    }
    fwrite(buf.data(), 8, buf.size(), f);

    memcpy(h.magic, "VLOADTR1", 8);
    h.version = 1; h.header_size = sizeof(Header);
    h.num_records = h.unique_count = n; h.key_domain = num;
    h.key_size = key_size; h.value_size = value_size;
    h.unique_ratio = 1.0; h.zipf_alpha = 0.0; h.seed = seed; h.flags = 1;  // FLAG_EXACT_UNIQUE_COUNT
    fseek(f, 0, SEEK_SET);
    fwrite(&h, sizeof(h), 1, f);
    if (fclose(f) != 0) throw std::runtime_error("write failed: " + out);
    printf("{\"num_records\": %" PRIu64 ", \"key_domain\": %" PRIu64 "}\n", n, num);
    return 0;
  } catch (const std::exception& e) {
    fprintf(stderr, "fillseq_trace: %s\n", e.what());
    return 2;
  }
}
