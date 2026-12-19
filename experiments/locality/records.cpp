// A streak continues when a queried player's score exceeds their mentor's score.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint8_t;
using std::uint32_t;
using std::uint64_t;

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
    uint32_t n, laps, seed, shuffled;
    if (!read_number(n) || !read_number(laps) || !read_number(seed) || !read_number(shuffled) ||
        !std::has_single_bit(n) || n > 2097152 || laps < 1 || laps > 4194304 / n || shuffled > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> score(n), mentor(n), order(n);
    const auto bits = std::countr_zero(n);
    uint32_t state = seed;
    for (uint32_t i = 0; i < n; ++i) {
        state = 1664525u * state + 1013904223u;
        score[i] = (((8 * i) >> bits) << 16) + (state >> 16);
        state = 1664525u * state + 1013904223u;
        mentor[i] = (uint64_t{state} * n) >> 32;
        order[i] = shuffled ? (((i ^ (i >> 7)) * 2654435761u + seed) & (n - 1)) : i;
    }

#ifdef CACHED
    std::vector<uint8_t> wins(n);
    for (uint32_t id = 0; id < n; ++id)
        wins[id] = score[id] > score[mentor[id]];
#endif
    uint32_t runs = 0, length = 0, longest = 0;
    for (uint32_t pass = 0; pass < laps; ++pass) {
        for (uint32_t id : order) {
#ifdef CACHED
            const bool won = wins[id];
#else
            const bool won = score[id] > score[mentor[id]];
#endif
            if (won) {
                ++length;
                longest = std::max(longest, length);
            } else {
                runs += length != 0;
                length = 0;
            }
        }
    }
    runs += length != 0;
    std::cout << runs << ' ' << longest << '\n';
}
