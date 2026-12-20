// Add the winning margin of the district that just reported.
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

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, districts, state;
    std::string order;
    if (!number(n) || !number(districts) || !(std::cin >> order) || !number(state) ||
        !n || n > 1048576 || districts > 1048576 || !std::has_single_bit(districts) ||
        (order != "sequential" && order != "scattered")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef MARGIN
    std::vector<int32_t> margins(districts);
#else
    struct Counts { int32_t first, second; };
    std::vector<Counts> counts(districts);
#endif
    const bool scattered = order == "scattered";
    uint64_t total = 0;
    for (uint64_t i = 0; i < n; ++i) {
        state = state * 2862933555777941757ULL + 3037000493ULL;
        const uint64_t district = (scattered ? state >> 44 : i) & (districts - 1);
        const int32_t a = (state >> 36) & 31, b = (state >> 28) & 31;
        // No candidate can receive more than 31 * 2^20 votes.
#ifdef MARGIN
        auto& lead = margins[district];
        lead += a - b;
        total += std::abs(lead);
#else
        auto& [first, second] = counts[district];
        first += a;
        second += b;
        total += std::abs(first - second);
#endif
    }
    std::cout << total << '\n';
}
