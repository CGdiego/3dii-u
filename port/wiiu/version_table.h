#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <map>
#include <vector>

namespace wiiu::versions {
using Bytes = std::vector<uint8_t>;
using Installed = std::map<uint64_t, uint16_t>;
constexpr uint64_t update_bit = 0x0000000e00000000ULL;
constexpr size_t table_size = 32 + 65536 * 16;
struct Edit { uint32_t offset; uint64_t title; uint16_t before, after; };

inline uint64_t big(const uint8_t* p, unsigned n) {
    uint64_t value = 0;
    while (n--) value = value * 256 + *p++;
    return value;
}
inline bool plan(const Bytes& db, const Installed& titles, std::vector<Edit>& edits) {
    edits.clear();
    const uint8_t header[] = {'M','P','H','T',0,0,0,32,0,0,0,16,0,0,0,48,0,0,255,255,0,0,0,4};
    if (db.size() != table_size || std::memcmp(db.data(), header, sizeof header)) return false;
    std::map<uint64_t,uint16_t> seen;
    for (size_t i = 32; i < db.size(); i += 16) {
        const auto row = db.data() + i;
        const uint64_t id = big(row, 8);
        const uint64_t base = id & ~update_bit;
        if (id != base && id != (base | update_bit)) continue;
        const auto game = titles.find(base);
        if (game == titles.end()) continue;
        if (big(row + 8, 4) != 0xffff || !seen.emplace(id, 0).second) {
            edits.clear();
            return false;
        }
        // Explicitly forget the installed update's remembered requirement.
        // The base row must remain launchable after the update is removed.
        const uint16_t installed = id == base ? game->second : 0;
        const auto required = static_cast<uint16_t>(big(row + 12, 2));
        if (required > installed)
            edits.push_back({static_cast<uint32_t>(i + 12), id, required, installed});
    }
    return true;
}
} // namespace versions
