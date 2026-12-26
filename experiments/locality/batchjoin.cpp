// Sum the numbers of probes matching a category in their own batch.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

constexpr uint32_t batch = 8192;
constexpr uint32_t probes = 256;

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
        !count || count > 2097152 || (order != "uniform" && order != "block")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t groups = std::max(1u, n / 3);
    const bool block = order == "block";
    std::vector<uint32_t> categories(n), keys(n);
    for (auto& category : categories) category = draw(state, groups);
    for (uint32_t begin = 0; begin < n; begin += batch) {
        const uint32_t end = std::min(begin + batch, n);
        const uint32_t offset = block ? begin : 0;
        const uint32_t bound = block ? end - begin : n;
        for (uint32_t i = begin; i < end; ++i) keys[i] = offset + draw(state, bound);
    }

#ifdef MAPPED
    for (auto& key : keys) key = categories[key];
#endif
    std::vector<uint32_t> stamp(groups);
    uint64_t total = 0, serial = 0;
    for (uint32_t begin = 0; begin < n; begin += batch) {
        const uint32_t end = std::min(begin + batch, n);
        const uint32_t current = begin / batch + 1;
        for (uint32_t i = begin; i < end; ++i) {
#ifdef MAPPED
            stamp[keys[i]] = current;
#else
            stamp[categories[keys[i]]] = current;
#endif
        }
        for (uint32_t p = 0; p < probes; ++p) {
            ++serial;
            if (stamp[draw(state, groups)] == current) total += serial;
        }
    }
    std::cout << total << '\n';
}
