// Sum distances between equal keys with packed or separate per-slot counters.
#include <bit>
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
    uint32_t n, slots, active, multiplier, state;
    if (!number(n) || !number(slots) || !number(active) || !number(multiplier) || !number(state) ||
        !n || n > 1048576 || slots > 524288 || active > slots || !std::has_single_bit(slots) ||
        !std::has_single_bit(active) || !(multiplier & 1u) || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef SPLIT
    std::vector<uint64_t> counts(slots), sums(slots);
#else
    struct Slot { uint64_t count, sum; };
    std::vector<Slot> table(slots);
#endif
    uint64_t answer = 0;
    for (uint32_t i = 1; i <= n; ++i) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        const uint32_t key = (state >> 13) & (active - 1);
        // An odd multiplier permutes the slots modulo their power-of-two count.
        const uint32_t physical = (key * multiplier) & (slots - 1);
#ifdef SPLIT
        auto& count = counts[physical];
        auto& sum = sums[physical];
#else
        auto& [count, sum] = table[physical];
#endif
        // Even if every key is equal, the total is (n^3 - n) / 6.
        answer += i * count - sum;
        ++count;
        sum += i;
    }
    std::cout << answer << '\n';
}
