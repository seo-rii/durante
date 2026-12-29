// Find the largest backlog after service in a sequence of queue changes.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static int32_t draw(uint64_t& state, uint32_t bound) {
    state = state * 6364136223846793005ULL + 1442695040888963407ULL;
    return ((state >> 32) * bound) >> 32;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t count, state;
    std::string order;
    if (!number(count) || !(std::cin >> order) || !number(state) ||
        !count || count > 2097152 || (order != "burst" && order != "mixed")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t width = order == "burst" ? 64 : 1;
    std::vector<int32_t> changes(n);
    for (uint32_t first = 0; first < n; first += width) {
        const int32_t bias = draw(state, 2) ? 32 : -32;
        const uint32_t end = std::min(first + width, n);
        for (uint32_t i = first; i < end; ++i) {
            const int32_t arrivals = draw(state, 32);
            const int32_t capacity = draw(state, 32);
            changes[i] = arrivals - capacity + bias;
        }
    }

    int32_t best = 0;
#ifdef PREFIX
    int32_t total = 0, lowest = 0;
    for (int32_t change : changes) {
        total += change;
        lowest = std::min(lowest, total);
        best = std::max(best, total - lowest);
    }
#else
    int32_t waiting = 0;
    for (int32_t change : changes) {
        waiting = std::max(0, waiting + change);
        best = std::max(best, waiting);
    }
#endif
    std::cout << best << '\n';
}
