// Count cells covered by one or more intervals and by two or more intervals.
#include <algorithm>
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
    uint32_t n, scale, state;
    if (!number(n) || !number(scale) || !number(state) ||
        n < 1 || n > 131072 || scale < 1 || scale > 64) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef SWEEP
    std::vector<uint32_t> events;
    events.reserve(2 * n);
#else
    std::vector<int> delta(n * scale + 1);
#endif
    auto next = [&]() { return state = state * 1664525u + 1013904223u; };
    for (uint32_t i = 0; i < n; ++i) {
        uint32_t left = (uint64_t(next()) * n) >> 32;
        uint32_t right = std::min(n, left + 1 + (next() >> 30));
#ifdef SWEEP
        events.push_back((scale * left) << 1);
        events.push_back(((scale * right) << 1) | 1);
#else
        ++delta[scale * left];
        --delta[scale * right];
#endif
    }

    uint32_t covered = 0, doubled = 0;
    int active = 0;
#ifdef SWEEP
    std::sort(events.begin(), events.end());
    uint32_t previous = 0;
    for (uint32_t event : events) {
        uint32_t position = event >> 1;
        if (active > 0) covered += position - previous;
        if (active > 1) doubled += position - previous;
        active += (event & 1) ? -1 : 1;
        previous = position;
    }
#else
    for (int step : delta) {
        active += step;
        covered += active > 0;
        doubled += active > 1;
    }
#endif
    std::cout << covered << ' ' << doubled << '\n';
}
