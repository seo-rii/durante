// Measure the longest uninterrupted stretch of shelves with nonzero status.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

using std::uint8_t;
using std::uint32_t;
using std::uint64_t;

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
    const uint32_t class_count = (n + 8) / 9;
    std::vector<uint8_t> statuses(class_count);
    std::vector<uint32_t> classes(n), visits(n);
    for (auto& status : statuses) status = draw(state, 8);
    for (auto& product : classes) product = draw(state, class_count);
    std::iota(visits.begin(), visits.end(), 0u);
    const uint32_t width = order == "local" ? 320 : n;
    for (uint32_t first = 0; first < n; first += width) {
        for (uint32_t size = std::min(width, n - first); size > 1; --size) {
            std::swap(visits[first + size - 1], visits[first + draw(state, size)]);
        }
    }

#ifdef MAPPED
    std::vector<uint8_t> mapped(n);
    for (uint32_t i = 0; i < n; ++i) mapped[i] = statuses[classes[i]];
#endif
    uint32_t current = 0, best = 0;
    for (uint32_t shelf : visits) {
#ifdef MAPPED
        const uint8_t status = mapped[shelf];
#else
        const uint8_t status = statuses[classes[shelf]];
#endif
        current = status ? current + 1 : 0;
        best = std::max(best, current);
    }
    std::cout << best << '\n';
}
