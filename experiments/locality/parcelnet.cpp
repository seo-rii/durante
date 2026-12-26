// Cancel departures against arrivals at each depot.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;
using std::uint64_t;

struct Parcel {
    uint32_t origin, destination;
};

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
    const uint32_t depot_count = (n + 4) / 5;
    const uint32_t width = order == "local" ? 2048 : n;
    std::vector<uint32_t> depots(n);
    for (auto& depot : depots) depot = draw(state, depot_count);
    std::vector<Parcel> parcels(n);
    for (uint32_t first = 0; first < n; first += width) {
        const uint32_t len = std::min(width, n - first);
        for (uint32_t i = first; i < first + len; ++i) {
            parcels[i].origin = first + draw(state, len);
            parcels[i].destination = first + draw(state, len);
        }
    }

    std::vector<int32_t> balance(depot_count);
#ifdef STATION
    std::vector<int32_t> net(n);
    for (auto [from, to] : parcels) {
        --net[from];
        ++net[to];
    }
    for (uint32_t i = 0; i < n; ++i) balance[depots[i]] += net[i];
#else
    for (auto [from, to] : parcels) {
        --balance[depots[from]];
        ++balance[depots[to]];
    }
#endif
    int32_t surplus = 0;
    for (auto b : balance) if (b > 0) surplus += b;
    std::cout << surplus << '\n';
}
