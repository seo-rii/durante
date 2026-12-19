// Sum each day's number of distinct visitors, weighted by the day index.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>

using std::uint32_t;

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, days, visits, state;
    if (!read_number(n) || !read_number(days) || !read_number(visits) || !read_number(state) ||
        !std::has_single_bit(n) || n > 4194304 || days < 1 || days > 64 ||
        visits < 1 || visits > 8192 || state == 0) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto* last = static_cast<uint32_t*>(std::calloc(n, sizeof(uint32_t)));
    if (!last) return 1;
    uint32_t score = 0;
    for (uint32_t day = 1; day <= days; ++day) {
#ifdef STAMP
        const auto mark = day;
#else
        if (day > 1) std::fill_n(last, n, 0u);
        const uint32_t mark = 1;
#endif
        uint32_t distinct = 0;
        for (uint32_t i = 0; i < visits; ++i) {
            state ^= state << 13;
            state ^= state >> 17;
            state ^= state << 5;
            const auto visitor = state & (n - 1);
            distinct += last[visitor] != mark;
            last[visitor] = mark;
        }
        score += day * distinct;
    }
    std::free(last);
    std::cout << score << '\n';
}
