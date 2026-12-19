// Repeated daily event schedules with cumulative prefix counts.
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

class Tallies {
#ifdef BLOCKED
    static constexpr uint32_t width = 256;
    std::vector<uint32_t> cells, blocks;

public:
    explicit Tallies(uint32_t n) : cells(n), blocks((n + width - 1) / width) {}

    void add(uint32_t x) {
        ++cells[x];
        ++blocks[x / width];
    }

    uint32_t prefix(uint32_t x) const {
        uint32_t count = 0;
        const uint32_t block = x / width;
        for (uint32_t i = 0; i < block; ++i) count += blocks[i];
        for (uint32_t i = block * width; i <= x; ++i) count += cells[i];
        return count;
    }
#else
    std::vector<uint32_t> tree;

public:
    explicit Tallies(uint32_t n) : tree(n + 1) {}

    void add(uint32_t x) {
        for (uint32_t i = x + 1; i < tree.size(); i += i & -i) ++tree[i];
    }

    uint32_t prefix(uint32_t x) const {
        uint32_t count = 0;
        for (uint32_t i = x + 1; i; i &= i - 1) count += tree[i];
        return count;
    }
#endif
};

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, period, days, seed, mix;
    if (!read_number(n) || !read_number(period) || !read_number(days) || !read_number(seed) ||
        !read_number(mix) || !std::has_single_bit(n) || n > 262144 ||
        period < 1 || period > 65536 || days < 1 || days > 65536 ||
        uint64_t(period) * days > 1048576 || mix > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    Tallies tally(n);
    uint64_t total = 0, weighted = 0;
    for (uint32_t day = 0; day < days; ++day) {
        uint32_t state = seed;
        for (uint32_t j = 0; j < period; ++j) {
            state = state * 1664525u + 1013904223u;
            const uint32_t cell = (state >> 14) & (n - 1);
            const bool update = mix == 0 ? j % 64 != 63 : j % 4 == 0;
            if (update) {
                tally.add(cell);
            } else {
                const uint64_t count = tally.prefix(cell);
                total += count;
                weighted += count * (day * period + j + 1);
            }
        }
    }
    std::cout << total << ' ' << weighted << '\n';
}
