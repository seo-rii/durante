// Sum absolute changes between successive return intervals.
#include <bit>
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

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, objects, state;
    std::string order;
    if (!number(n) || !number(objects) || !(std::cin >> order) || !number(state) ||
        !n || n > 1048576 || objects < 64 || objects > 524288 || !std::has_single_bit(objects) ||
        (order != "uniform" && order != "hot")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef COLUMNS
    std::vector<uint32_t> previous(objects), last(objects);
#else
    struct Record { uint32_t older, newer; };
    std::vector<Record> records(objects);
#endif
    const bool hot = order == "hot";
    uint64_t total = 0;
    for (uint32_t time = 1; time <= n; ++time) {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        const uint64_t limit = hot && (state >> 61) ? objects / 64 : objects;
        const uint64_t key = (state >> 42) & (limit - 1);
#ifdef COLUMNS
        auto& older = previous[key];
        auto& newer = last[key];
#else
        auto& [older, newer] = records[key];
#endif
        if (older) {
            const uint32_t a = newer - older, b = time - newer;
            total += a > b ? a - b : b - a;
        }
        older = newer;
        newer = time;
    }
    std::cout << total << '\n';
}
