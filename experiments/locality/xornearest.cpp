// Compute minimum XOR distances by trie lookup or a sweep over all keys.
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t bits, count, varying, state;
    if (!number(bits) || !number(count) || !number(varying) || !number(state) ||
        bits < 2 || bits > 19 || !count || count > 65536 || varying > bits || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto next = [&state]() {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        return state;
    };
    const uint32_t limit = 1u << bits;
#ifdef SWEEP
    // Every possible distance is strictly less than limit.
    std::vector<uint32_t> distance(limit, limit);
    for (uint32_t i = 0; i < limit / 2; ++i) distance[next() & (limit - 1)] = 0;
    for (uint32_t bit = 1; bit < limit; bit <<= 1) {
        for (uint32_t base = 0; base < limit; base += 2 * bit) {
            for (uint32_t lo = base; lo < base + bit; ++lo) {
                const uint32_t a = distance[lo], b = distance[lo + bit];
                distance[lo] = std::min(a, b + bit);
                distance[lo + bit] = std::min(b, a + bit);
            }
        }
    }
    auto nearest = [&distance](uint32_t query) { return distance[query]; };
#else
    // No child points back to the root, so zero marks a missing edge.
    std::vector<std::array<uint32_t, 2>> trie;
    trie.reserve(2 * limit - 1);
    trie.push_back({});
    for (uint32_t i = 0; i < limit / 2; ++i) {
        const uint32_t key = next() & (limit - 1);
        uint32_t row = 0;
        for (uint32_t bit = limit / 2; bit; bit >>= 1) {
            const unsigned side = (key & bit) != 0;
            if (!trie[row][side]) {
                trie[row][side] = trie.size();
                trie.push_back({});
            }
            row = trie[row][side];
        }
    }
    auto nearest = [&trie, limit](uint32_t query) {
        uint32_t row = 0, distance = 0;
        for (uint32_t bit = limit / 2; bit; bit >>= 1) {
            unsigned side = (query & bit) != 0;
            if (!trie[row][side]) {
                distance |= bit;
                side ^= 1;
            }
            row = trie[row][side];
        }
        return distance;
    };
#endif
    const uint32_t mask = (1u << varying) - 1;
    uint64_t sum = 0;
    uint32_t matches = 0;
    for (uint32_t i = 1; i <= count; ++i) {
        const uint32_t d = nearest(next() & mask);
        sum += uint64_t(i) * d;
        matches += d == 0;
    }
    std::cout << sum << ' ' << matches << '\n';
}
