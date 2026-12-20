// Count discrete slots covered by at least k half-open intervals.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;
using std::uint64_t;

template <typename T>
static bool number(T& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, horizon, k;
    uint64_t state;
    std::string mode;
    if (!number(n) || !number(horizon) || !number(k) || !(std::cin >> mode) || !number(state) ||
        !n || n > 131072 || !horizon || horizon > 1048576 || !k || k > n ||
        (mode != "clustered" && mode != "uniform") || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t span = mode == "uniform" ? horizon : (horizon + 3) / 4;
#ifdef SWEEP
    std::vector<uint32_t> events;
    events.reserve(2 * n);
#else
    std::vector<int32_t> changes(horizon + 1);
#endif
    for (uint32_t i = 0; i < n; ++i) {
        state ^= state >> 12;
        state ^= state << 25;
        state ^= state >> 27;
        const uint64_t word = state * 2685821657736338717ULL;
        const uint32_t start = ((word >> 32) * span) >> 32;
        const uint32_t length = 1 + ((word >> 27) & 31);
        const uint32_t end = std::min(start + length, horizon);
#ifdef SWEEP
        // At a tie, remove ending intervals before adding starting ones.
        events.push_back(2 * start + 1);
        events.push_back(2 * end);
#else
        ++changes[start];
        --changes[end];
#endif
    }
    const int32_t threshold = static_cast<int32_t>(k);
    int32_t active = 0;
    uint32_t answer = 0;
#ifdef SWEEP
    std::sort(events.begin(), events.end());
    uint32_t previous = 0;
    for (uint32_t event : events) {
        const uint32_t time = event >> 1;
        if (active >= threshold) answer += time - previous;
        active += (event & 1) ? 1 : -1;
        previous = time;
    }
#else
    for (uint32_t t = 0; t < horizon; ++t) {
        active += changes[t];
        answer += active >= threshold;
    }
#endif
    std::cout << answer << '\n';
}
