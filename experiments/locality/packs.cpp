// Choose a subset of the items, with at most one copy of each.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

struct Item {
    uint32_t weight, value;
};

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

static uint32_t solve(const std::vector<Item>& items, uint32_t limit) {
#ifdef VALUE
    uint32_t total = 0;
    for (auto item : items) total += item.value;
    // An unreachable entry plus one item still fits in 32 bits.
    std::vector<uint32_t> cost(total + 1, limit + 1);
    cost[0] = 0;
    uint32_t prefix = 0;
    for (auto [w, v] : items) {
        prefix += v;
        for (uint32_t x = prefix; x >= v; --x)
            cost[x] = std::min(cost[x], cost[x - v] + w);
    }
    while (cost[total] > limit) --total;
    return total;
#else
    std::vector<uint32_t> best(limit + 1);
    for (auto [w, v] : items) {
        for (uint32_t x = limit; x >= w; --x)
            best[x] = std::max(best[x], best[x - w] + v);
    }
    return best[limit];
#endif
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, limit;
    if (!number(n) || n == 0 || n > 256 || !number(limit) || limit > 256 * 1024) return 1;
    std::vector<Item> items(n);
    for (auto& [w, v] : items) {
        if (!number(w) || w == 0 || w > 1024 || !number(v) || v == 0 || v > 1024) return 1;
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    std::cout << solve(items, limit) << '\n';
}
