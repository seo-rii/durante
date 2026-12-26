// Sum retail charges with either tier IDs or prices in the SKU table.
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

static uint32_t draw(uint64_t& state, uint32_t bound) {
    state = state * 6364136223846793005ULL + 1442695040888963407ULL;
    return ((state >> 32) * bound) >> 32;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t count, state;
    std::string order;
    if (!number(count) || !(std::cin >> order) || !number(state) ||
        !count || count > 2097152 || (order != "global" && order != "local")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t tier_count = std::max(1u, n / 4);
    const uint32_t width = order == "local" ? 1024 : n;
    std::vector<uint32_t> prices(tier_count), catalog(n), purchases(n);
    for (auto& price : prices) price = 1 + draw(state, 1000000);
    for (auto& tier : catalog) tier = draw(state, tier_count);
    for (uint32_t first = 0; first < n; first += width) {
        const uint32_t len = std::min(width, n - first);
        for (uint32_t i = 0; i < len; ++i) purchases[first + i] = first + draw(state, len);
    }

    uint64_t total = 0;
#ifdef PREPRICED
    for (auto& tier : catalog) tier = prices[tier];
    for (uint32_t sku : purchases) total += catalog[sku];
#else
    for (uint32_t sku : purchases) total += prices[catalog[sku]];
#endif
    std::cout << total << '\n';
}
