// Check each issuing office on demand or precompute expiry times by badge.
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

static std::vector<uint32_t> requests(uint64_t& state, uint32_t n, uint32_t width) {
    std::vector<uint32_t> badges(n);
    for (uint32_t first = 0; first < n; first += width) {
        const uint32_t length = std::min(width, n - first);
        for (uint32_t i = first; i < first + length; ++i) badges[i] = first + draw(state, length);
    }
    return badges;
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
    const uint32_t offices = (n + 6) / 7;
    std::vector<uint32_t> expiry(offices), badges(n);
    for (auto& time : expiry) time = draw(state, n + 1);
    for (auto& office : badges) office = draw(state, offices);
    const auto entries = requests(state, n, order == "local" ? 768 : n);

#ifdef MAPPED
    for (auto& office : badges) office = expiry[office];
    auto expires = [&](uint32_t badge) { return badges[badge]; };
#else
    auto expires = [&](uint32_t badge) { return expiry[badges[badge]]; };
#endif
    uint32_t denied = 0;
    for (uint32_t i = 0; i < n; ++i) denied += i >= expires(entries[i]);
    std::cout << denied << '\n';
}
