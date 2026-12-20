// Sum rectangle queries using an integral image or one prefix table per row.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static uint64_t next_word(uint64_t& state) {
    state = state * 2862933555777941757ULL + 3037000493ULL;
    return state;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, size, state;
    std::string mode;
    if (!number(n) || !number(size) || !(std::cin >> mode) || !number(state) ||
        !n || n > 131072 || !size || size > 1024 ||
        (mode != "central" && mode != "global")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t side = size, stride = side + 1;
    std::vector<uint32_t> prefix(stride * stride);
    for (uint32_t y = 1; y <= side; ++y) {
        uint32_t row = 0;
        for (uint32_t x = 1; x <= side; ++x) {
            row += next_word(state) >> 56;
            const uint32_t pos = y * stride + x;
#ifdef ROWS
            prefix[pos] = row;
#else
            prefix[pos] = row + prefix[pos - stride];
#endif
        }
    }

    const uint32_t span = mode == "central" ? std::min(side, 64u) : side;
    const uint32_t offset = (side - span) / 2;
    uint64_t total = 0;
    for (uint64_t i = 0; i < n; ++i) {
        const uint64_t word = next_word(state);
        const uint32_t h = std::min(side, 1 + (uint32_t(word >> 28) & 15));
        const uint32_t w = std::min(side, 1 + (uint32_t(word >> 22) & 63));
        const uint32_t top = offset + (((word >> 48) * (span - h + 1)) >> 16);
        const uint32_t left = offset + ((((word >> 32) & 65535) * (span - w + 1)) >> 16);
        const uint32_t bottom = top + h, right = left + w;
#ifdef ROWS
        for (uint32_t y = top + 1; y <= bottom; ++y) {
            total += prefix[y * stride + right] - prefix[y * stride + left];
        }
#else
        const uint32_t lower = prefix[bottom * stride + right] - prefix[bottom * stride + left];
        const uint32_t upper = prefix[top * stride + right] - prefix[top * stride + left];
        total += lower - upper;
#endif
    }
    std::cout << total << '\n';
}
