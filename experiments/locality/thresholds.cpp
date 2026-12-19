// Count values at or below each threshold, with or without sorting the array.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

static bool read_number(uint32_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

static uint32_t draw(uint32_t& state) {
    state = state * 1664525u + 1013904223u;
    return state >> 16;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, q, state;
    if (!read_number(n) || !read_number(q) || !read_number(state) ||
        n < 1 || n > 524288 || q < 1 || q > 512) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    uint32_t queries = ~state;
    std::vector<uint32_t> values(n);
    for (auto& x : values) x = draw(state);
#ifdef SORTED
    std::sort(values.begin(), values.end());
#endif
    for (uint32_t i = 0; i < q; ++i) {
        const uint32_t t = draw(queries);
#ifdef SORTED
        const auto count = std::upper_bound(values.begin(), values.end(), t) - values.begin();
#else
        uint32_t count = 0;
        for (auto x : values) count += (x <= t);
#endif
        std::cout << count << '\n';
    }
}
