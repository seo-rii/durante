// Accumulate the states reached after reading successive base-four digits.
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

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, width, steps, seed;
    if (!number(n) || !number(width) || !number(steps) || !number(seed) ||
        n < 1 || n > 1048576 || width < 1 || width > n || n % width != 0 ||
        steps > 1048576) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto index = [=](uint32_t state, uint32_t digit) {
#ifdef COLUMNS
        return digit * n + state;
#else
        return state * 4 + digit;
#endif
    };
    std::vector<uint32_t> table(4 * n);
    for (uint32_t state = 0; state < n; ++state) {
        uint32_t base = state - state % width;
        for (uint32_t digit = 0; digit < 4; ++digit)
            table[index(state, digit)] = base + (4 * state + digit) % width;
    }
    uint32_t state = seed % n;
    uint64_t total = 0;
    for (uint32_t i = 0; i < steps; ++i) {
        seed = 1664525u * seed + 1013904223u;
        state = table[index(state, seed >> 30)];
        total += state;
    }
    std::cout << total << ' ' << state << '\n';
}
