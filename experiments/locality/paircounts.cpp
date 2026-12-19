// Count pairs of positions with equal keys, using a table or sorted runs.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool read_number(uint32_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, k, state;
    if (!read_number(n) || !read_number(k) || !read_number(state) ||
        n < 1 || n > 524288 || k < 1 || k > 16777216) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto draw = [&]() -> uint32_t {
        state = state * 1664525u + 1013904223u;
        return (uint64_t{state} * k) >> 32;
    };
    uint64_t pairs = 0;
#ifdef SORTED
    std::vector<uint32_t> keys;
    keys.reserve(n);
    for (uint32_t i = 0; i < n; ++i) keys.push_back(draw());
    std::sort(keys.begin(), keys.end());
    for (uint32_t i = 0; i < n;) {
        uint32_t end = i + 1;
        while (end < n && keys[end] == keys[i]) ++end;
        const uint64_t count = end - i;
        pairs += count * (count - 1) / 2;
        i = end;
    }
#else
    std::vector<uint32_t> counts(k);
    for (uint32_t i = 0; i < n; ++i) pairs += counts[draw()]++;
#endif
    std::cout << pairs << '\n';
}
