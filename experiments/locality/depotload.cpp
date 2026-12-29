// Find the busiest depot directly or by combining each site's deliveries first.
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
    const uint32_t depot_count = std::max(1u, n / 6);
    const uint32_t width = order == "local" ? 4096 : n;
    std::vector<uint32_t> depots(n), sites(n);
    for (auto& depot : depots) depot = draw(state, depot_count);
    for (uint32_t first = 0; first < n; first += width) {
        const uint32_t length = std::min(width, n - first);
        const uint32_t hot = std::max(1u, length / 16);
        for (uint32_t i = first; i < first + length; ++i) {
            sites[i] = first + draw(state, i % 3 == 2 ? hot : length);
        }
    }

    std::vector<uint32_t> loads(depot_count);
#ifdef GROUPED
    std::vector<uint32_t> weights(n);
    for (uint32_t i = 0; i < n; ++i) weights[sites[i]] += 1 + i % 16;
    for (uint32_t site = 0; site < n; ++site) loads[depots[site]] += weights[site];
#else
    for (uint32_t i = 0; i < n; ++i) loads[depots[sites[i]]] += 1 + i % 16;
#endif
    const auto winner = std::max_element(loads.begin(), loads.end());
    std::cout << uint64_t(*winner) * depot_count + (winner - loads.begin()) << '\n';
}
