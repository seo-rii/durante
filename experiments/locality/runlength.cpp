// Encoded byte count (symbol + base-128 length) and sum of exclusive run ends.
#include <bit>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

using std::uint8_t;
using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

#ifdef WORD
static uint64_t load(const uint8_t* p) {
    uint64_t word;
    std::memcpy(&word, p, sizeof(word));
    if constexpr (std::endian::native == std::endian::big) return __builtin_bswap64(word);
    return word;
}
#endif

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, rate, state;
    if (!number(n) || !number(rate) || !number(state) ||
        n < 1 || n > 1048576 || rate > 65536) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint8_t> bytes(n);
    uint8_t value = 0;
    for (auto& b : bytes) {
        state = state * 1664525u + 1013904223u;
        if ((state >> 16) < rate) value = static_cast<uint8_t>(state >> 8);
        b = value;
    }

    uint32_t start = 0, size = 0;
    uint64_t checksum = 0;
    auto finish = [&](uint32_t end) {
        uint32_t length = end - start;
        size += 2 + (length >= 128) + (length >= 16384);
        checksum += end;
        start = end;
    };
    uint32_t i = 1;
#ifdef WORD
    constexpr uint64_t low = 0x7f7f7f7f7f7f7f7full;
    for (; i + 8 <= n; i += 8) {
        uint64_t diff = load(bytes.data() + i) ^ load(bytes.data() + i - 1);
        // Each unequal byte sets its high bit. The additions cannot carry into adjacent bytes.
        uint64_t mask = (((diff & low) + low) | diff) & ~low;
        while (mask) {
            finish(i + std::countr_zero(mask) / 8);
            mask &= mask - 1;
        }
    }
#endif
    for (; i < n; ++i)
        if (bytes[i] != bytes[i - 1]) finish(i);
    finish(n);
    std::cout << size << ' ' << checksum << '\n';
}
