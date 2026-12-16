#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <vector>

namespace p15
{
struct range {
  uint64_t first;
  uint64_t end;
  unsigned region;
};

inline std::vector<range> load_ranges()
{
  const char* path = std::getenv("CACHELAB_REGIONS");
  if (!path || !*path)
    return {};
  std::ifstream file(path);
  std::string line;
  if (!std::getline(file, line) || line != "region\ttensor\tstart\tend")
    throw std::runtime_error("invalid P15 tensor range file");
  std::vector<range> output;
  while (std::getline(file, line)) {
    std::istringstream record(line);
    std::string label, tensor;
    uint64_t first = 0, end = 0;
    if (!(record >> label >> tensor >> first >> end) || (label != "weight" && label != "kv") || first >= end)
      throw std::runtime_error("invalid P15 tensor address range");
    output.push_back({first, end, label == "weight" ? 0u : 1u});
  }
  std::sort(output.begin(), output.end(), [](auto a, auto b) { return a.first < b.first; });
  std::vector<range> merged;
  for (auto current : output) {
    if (!merged.empty() && current.first < merged.back().end) {
      if (current.region != merged.back().region)
        throw std::runtime_error("weight and KV address ranges overlap");
      merged.back().end = std::max(merged.back().end, current.end);
    } else {
      merged.push_back(current);
    }
  }
  return merged;
}

struct demand_stats {
  std::array<uint64_t, 3> hit{}, miss{};
  std::unordered_set<uint64_t> lines;
  uint64_t repeats = 0;
};

inline demand_stats demand;
inline uint64_t cross_candidates = 0, cross_permitted = 0, cross_issued = 0;

inline void record_demand(uint64_t address, uint64_t physical_address, bool hit)
{
  static const auto ranges = load_ranges();
  const auto higher = std::upper_bound(ranges.begin(), ranges.end(), address,
                                       [](auto addr, auto bytes) { return addr < bytes.first; });
  unsigned region = 2;
  if (higher != ranges.begin()) {
    const auto& bytes = *std::prev(higher);
    if (address < bytes.end)
      region = bytes.region;
  }
  ++(hit ? demand.hit : demand.miss)[region];
  // Count repeated requests by physical cache line, independently of virtual labels.
  if (!demand.lines.insert(physical_address / 64).second)
    ++demand.repeats;
}

inline bool allow_page(bool virtual_prefetch, bool same_page, bool warmup)
{
  static const char* mode = std::getenv("CACHELAB_PAGE_CROSSING");
  const bool allowed = same_page || (virtual_prefetch && !(mode && std::string(mode) == "blocked"));
  if (!same_page && !warmup) {
    ++cross_candidates;
    cross_permitted += allowed;
  }
  return allowed;
}

inline void record_prefetch(bool same_page, bool warmup, bool issued)
{
  cross_issued += !same_page && !warmup && issued;
}

inline void print()
{
  const std::array<const char*, 3> names{"weight", "kv", "other"};
  for (unsigned i = 0; i < names.size(); ++i)
    std::cout << "P15 region " << names[i] << " hits=" << demand.hit[i] << " misses=" << demand.miss[i] << '\n';
  std::cout << "P15 LLC repeats=" << demand.repeats << " unique=" << demand.lines.size() << '\n';
  std::cout << "P15 Berti crossing candidates=" << cross_candidates << " permitted=" << cross_permitted
            << " issued=" << cross_issued << '\n';
}
}
