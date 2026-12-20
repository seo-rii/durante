// Decode a binary prefix code with two adjacent code lengths.
#include <array>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static uint32_t little_endian(const unsigned char* p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) |
           (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    constexpr uint32_t max_count = 524288;
    constexpr uint32_t max_bytes = 8 + 19 * max_count / 8;
    // Read one extra byte to reject oversized input. The zero tail
    // permits a four-byte lookahead starting at the last payload byte.
    static unsigned char input[max_bytes + 3];
    std::cin.read(reinterpret_cast<char*>(input), max_bytes + 1);
    if (!std::cin.eof() || std::cin.bad() || std::cin.gcount() < 8) return 1;
    uint32_t b = little_endian(input), count = little_endian(input + 4);
    if (b < 8 || b > 19 || !count || count > max_count) return 1;
    const unsigned char* data = input + 8;
    uint32_t bytes = std::cin.gcount() - 8;
    if (bytes < (count * (b - 1) + 7) / 8 || bytes > (count * b + 7) / 8) return 1;
    uint32_t bits = 8 * bytes, shorts = 1u << (b - 2);

#ifdef TABLE
    struct Entry {
        uint32_t symbol, length;
    };
    std::vector<Entry> table(4 * shorts);
    for (uint32_t code = 0; code < 2 * shorts; ++code)
        table[code] = {code >> 1, b - 1};
    for (uint32_t code = 2 * shorts; code < 4 * shorts; ++code)
        table[code] = {code - shorts, b};
#else
    constexpr uint32_t leaf = 1u << 31;
    // Internal nodes start at one. At depth b-2 the left half
    // leads to short leaves and the right half to one more level.
    std::vector<std::array<uint32_t, 2>> tree(3 * shorts);
    for (uint32_t i = 1; i < shorts; ++i)
        tree[i] = {2 * i, 2 * i + 1};
    for (uint32_t i = 0; i < shorts / 2; ++i) {
        tree[shorts + i] = {leaf | (2 * i), leaf | (2 * i + 1)};
        tree[shorts + shorts / 2 + i] = {2 * shorts + 2 * i, 2 * shorts + 2 * i + 1};
    }
    for (uint32_t i = 0; i < shorts; ++i)
        tree[2 * shorts + i] = {leaf | (shorts + 2 * i), leaf | (shorts + 2 * i + 1)};
#endif

    uint32_t at = 0;
    uint64_t total = 0;
    for (uint32_t i = 0; i < count; ++i) {
#ifdef TABLE
        if (at == bits) return 1;
        const unsigned char* p = data + (at >> 3);
        uint32_t window = (uint32_t(p[0]) << 24) | (uint32_t(p[1]) << 16) |
                          (uint32_t(p[2]) << 8) | uint32_t(p[3]);
        const Entry& entry = table[(window << (at & 7)) >> (32 - b)];
        at += entry.length;
        if (at > bits) return 1;
        uint32_t symbol = entry.symbol;
#else
        uint32_t node = 1;
        do {
            if (at == bits) return 1;
            uint32_t bit = (data[at >> 3] >> (7 - (at & 7))) & 1u;
            node = tree[node][bit];
            ++at;
        } while (!(node & leaf));
        uint32_t symbol = node ^ leaf;
#endif
        total += uint64_t(i + 1) * (symbol + 1);
    }
    uint32_t padding = bits - at;
    if (padding >= 8 || (data[bytes - 1] & ((1u << padding) - 1))) return 1;
    std::cout << total << ' ' << at << '\n';
}
