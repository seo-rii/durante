// Count transitions using device IDs or precomputed endpoint zones.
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
    const uint32_t devices = (n + 2) / 3;
    std::vector<uint32_t> zones(devices), endpoints(n), visits(n);
    for (auto& zone : zones) zone = draw(state, 4);
    for (auto& device : endpoints) device = draw(state, devices);
    visits[0] = draw(state, n);
    if (order == "global") {
        for (uint32_t i = 1; i < n; ++i) visits[i] = draw(state, n);
    } else {
        const uint32_t width = std::min(n, 257u);
        for (uint32_t i = 1; i < n; ++i) {
            visits[i] = (visits[i - 1] + n + draw(state, width) - width / 2) % n;
        }
    }

#ifdef MAPPED
    for (auto& device : endpoints) device = zones[device];
    auto zone = [&](uint32_t v) { return endpoints[v]; };
#else
    auto zone = [&](uint32_t v) { return zones[endpoints[v]]; };
#endif
    uint32_t previous = zone(visits[0]);
    uint32_t changes = 0;
    for (uint32_t i = 1; i < n; ++i) {
        const uint32_t current = zone(visits[i]);
        changes += current != previous;
        previous = current;
    }
    std::cout << changes << '\n';
}
