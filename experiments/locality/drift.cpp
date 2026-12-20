// Track the selected robot in Cartesian or diagonal coordinates.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static uint64_t next_word(uint64_t& state) {
    state += 0x9e3779b97f4a7c15ULL;
    uint64_t z = state;
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, robots, state;
    std::string order;
    if (!number(n) || !number(robots) || !(std::cin >> order) || !number(state) ||
        !n || n > 786432 || robots < 64 || robots > 1048576 || !std::has_single_bit(robots) ||
        (order != "local" && order != "random")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    struct Position { int32_t a, b; };
    std::vector<Position> positions(robots);
    const bool local = order == "local";
    uint64_t block = 0, total = 0;
    for (uint64_t tick = 0; tick < n; ++tick) {
        const uint64_t word = next_word(state);
        uint64_t robot = (word >> 44) & (robots - 1);
        if (local) {
            if (tick % 64 == 0) block = robot & ~63ULL;
            robot = block | (robot & 63);
        }
        const int32_t dx = int32_t(word & 15) - int32_t((word >> 4) & 15);
        const int32_t dy = int32_t((word >> 8) & 15) - int32_t((word >> 12) & 15);
        // Each coordinate changes by at most 30, so its magnitude stays below 2^25.
        auto& [a, b] = positions[robot];
#ifdef DIAGONAL
        a += dx + dy;
        b += dx - dy;
        total += std::max(std::abs(a), std::abs(b));
#else
        a += dx;
        b += dy;
        total += std::abs(a) + std::abs(b);
#endif
    }
    std::cout << total << '\n';
}
