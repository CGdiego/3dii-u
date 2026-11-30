#pragma once

#include <array>
#include <cstdint>
#include <cstdio>
#include <string>
#include <string_view>

namespace kernel {
inline std::string mii_room_nickname(const std::array<std::uint8_t, 0x60>& mii,
                                     std::string_view console_id) {
    std::string name;
    // Ten Mii characters plus "-xxxxxxxx" fit Azahar's 20-character limit.
    for (unsigned i = 0; i < 10; ++i) {
        const unsigned c = mii[0x1a + 2 * i] | (unsigned(mii[0x1b + 2 * i]) << 8);
        if (!c) break;
        // Azahar allows ASCII letters, digits, spaces, '.', '_' and '-'.
        name += (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                (c >= '0' && c <= '9') || c == ' ' || c == '.' || c == '_' || c == '-' ? char(c) : '_';
    }
    while (!name.empty() && name.back() == ' ') name.pop_back();
    if (name.empty()) name = "WiiU";

    std::uint32_t hash = 2166136261u; // FNV-1a over the full public console ID.
    for (unsigned char byte : console_id)
        hash = (hash ^ byte) * 16777619u;
    char suffix[10];
    std::snprintf(suffix, sizeof suffix, "-%08x", unsigned(hash));
    return name + suffix;
}
}
