// Integrate the previous intensity only when the same station reports again.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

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
    uint32_t n, stations;
    uint64_t state;
    std::string order;
    if (!number(n) || !number(stations) || !(std::cin >> order) || !number(state) ||
        !n || n > 1572864 || !stations || stations > 1048576 ||
        (order != "cyclic" && order != "random")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef SPLIT
    std::vector<uint32_t> times(stations), intensities(stations);
#else
    struct Reading { uint32_t time, intensity; };
    std::vector<Reading> readings(stations);
#endif
    const bool random_order = order == "random";
    uint32_t cursor = 0;
    uint64_t total = 0;
    for (uint32_t i = 1; i <= n; ++i) {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        const uint32_t station = random_order ? ((state >> 32) * stations) >> 32 : cursor;
        if (++cursor == stations) cursor = 0;
#ifdef SPLIT
        auto& time = times[station];
        auto& intensity = intensities[station];
#else
        auto& [time, intensity] = readings[station];
#endif
        // The first observation contributes zero. The total is below n^2 * 2^20.
        total += uint64_t(intensity) * (i - time);
        time = i;
        intensity = (state >> 12) & 0xfffff;
    }
    std::cout << total << '\n';
}
