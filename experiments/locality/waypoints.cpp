// Repeat a route on a network with one left and one right road per intersection.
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

struct Road {
    uint32_t destination, toll;
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, width, start, hops;
    std::string itinerary;
    if (!number(n) || !number(width) || !number(start) || !number(hops) || !(std::cin >> itinerary) ||
        n > 1048576 || width < 4 || width > n || (width & (width - 1)) != 0 || n % width != 0 ||
        start >= n || hops > 1048576 || itinerary.size() > 64 ||
        itinerary.find_first_not_of("LR") != std::string::npos) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<std::array<Road, 2>> roads(n);
    for (uint32_t u = 0; u < n; ++u) {
        uint32_t base = u - u % width;
        for (uint32_t turn = 0; turn < 2; ++turn) {
            uint32_t next = base + (turn ? 221 * u + 7 : 109 * u + 1) % width;
            uint32_t toll = 1 + (17 * u + 31 * next + (turn ? 97 : 41)) % 65521;
            roads[u][turn] = {next, toll};
        }
    }

    uint32_t current = start;
    uint64_t paid = 0;
    std::size_t pos = 0;
    for (uint32_t i = 0; i < hops; ++i) {
        const Road& road = roads[current][itinerary[pos] == 'R'];
        paid += road.toll;
        current = road.destination;
        if (++pos == itinerary.size()) pos = 0;
    }
    std::cout << paid * n + current << '\n';
}
