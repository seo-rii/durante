// Repeat visits cost one extra unit each time a station is used.
#include <charconv>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <string>

using std::uint32_t;
using std::uint64_t;

static bool read_number(uint32_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

static uint32_t tariff(uint32_t station) {
    return 7 * station + 11;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, visits, state;
    if (!read_number(n) || !read_number(visits) || !read_number(state) ||
        n < 1 || n > 16777216 || visits < 1 || visits > 524288) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef LAZY
    std::unique_ptr<uint32_t[], decltype(&std::free)> table(
        static_cast<uint32_t*>(std::calloc(n, sizeof(uint32_t))), &std::free);
    if (!table) return 1;
#else
    auto table = std::make_unique_for_overwrite<uint32_t[]>(n);
    for (uint32_t i = 0; i < n; ++i) table[i] = tariff(i);
#endif
    uint64_t paid = 0;
    for (uint32_t i = 0; i < visits; ++i) {
        state = state * 22695477u + 1;
        const uint32_t station = (uint64_t{state} * n) >> 32;
#ifdef LAZY
        paid += tariff(station);
#endif
        paid += table[station]++;
    }
    std::cout << paid << '\n';
}
