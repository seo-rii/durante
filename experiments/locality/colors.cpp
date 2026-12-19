// Count matching pairs across two lists of integer color codes.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, k, spacing, state;
    if (!number(n) || !number(k) || !number(spacing) || !number(state) ||
        n < 1 || n > 262144 || k < 1 || k > 4096 || spacing < 1 || spacing > 1024) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto draw = [&]() {
        state = state * 1664525u + 1013904223u;
        return static_cast<uint32_t>((uint64_t(state) * k) >> 32) * spacing;
    };
    uint64_t pairs = 0;
#ifdef MERGE
    std::vector<uint32_t> left(n), right(n);
    std::generate(left.begin(), left.end(), draw);
    std::generate(right.begin(), right.end(), draw);
    std::sort(left.begin(), left.end());
    std::sort(right.begin(), right.end());
    uint32_t i = 0, j = 0;
    while (i < n && j < n) {
        const uint32_t code = std::min(left[i], right[j]);
        const uint32_t a = i, b = j;
        while (i < n && left[i] == code) ++i;
        while (j < n && right[j] == code) ++j;
        pairs += uint64_t(i - a) * (j - b);
    }
#else
    // Keep the same capacity across both spacings.
    std::vector<uint32_t> counts(k * 1024);
    for (uint32_t i = 0; i < n; ++i) ++counts[draw()];
    for (uint32_t i = 0; i < n; ++i) pairs += counts[draw()];
#endif
    std::cout << pairs << '\n';
}
