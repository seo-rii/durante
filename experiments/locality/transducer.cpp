// Sum the emissions of a rolling checksum on a seeded four-symbol stream.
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

struct Transition {
    uint32_t next, score;
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, width, steps, seed;
    if (!number(n) || !number(width) || !number(steps) || !number(seed) ||
        n > 524288 || width < 1 || width > n || n % width != 0 ||
        steps > 1048576 || seed == 0) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef SEPARATE
    std::vector<std::array<uint32_t, 4>> destinations(n), scores(n);
#else
    std::vector<std::array<Transition, 4>> table(n);
#endif
    for (uint32_t u = 0; u < n; ++u) {
        uint32_t base = u - u % width;
        for (uint32_t d = 0; d < 4; ++d) {
            uint32_t v = base + (31 * u + d + 1) % width;
            uint32_t score = (u + 1) * (v + 1) + d + 1;
#ifdef SEPARATE
            destinations[u][d] = v;
            scores[u][d] = score;
#else
            table[u][d] = {v, score};
#endif
        }
    }

    uint32_t state = seed % n;
    uint64_t total = 0;
    for (uint32_t i = 0; i < steps; ++i) {
        seed ^= seed << 13;
        seed ^= seed >> 17;
        seed ^= seed << 5;
        uint32_t digit = seed >> 30;
#ifdef SEPARATE
        total += scores[state][digit];
        state = destinations[state][digit];
#else
        const Transition& edge = table[state][digit];
        total += edge.score;
        state = edge.next;
#endif
    }
    std::cout << total << ' ' << state << '\n';
}
