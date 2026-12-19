// Sum the maxima of all complete fixed-width windows.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <deque>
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
    uint32_t n, width, mask, state;
    if (!number(n) || !number(width) || !number(mask) || !number(state) ||
        width < 1 || width > n || n > 1048576) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> values(n);
    for (uint32_t i = 0; i < n; ++i) {
        state = state * 1664525u + 1013904223u;
        values[i] = (state & mask) | ((i << 12) & ~mask);
    }
    uint64_t total = 0;
#ifdef BLOCKS
    std::vector<uint32_t> prefix(n), suffix(n);
    for (uint32_t start = 0; start < n; start += width) {
        const uint32_t end = std::min(start + width, n);
        uint32_t left = 0, right = 0;
        for (uint32_t j = 0; j < end - start; ++j) {
            left = std::max(left, values[start + j]);
            right = std::max(right, values[end - j - 1]);
            prefix[start + j] = left;
            suffix[end - j - 1] = right;
        }
    }
    for (uint32_t i = 0; i + width <= n; ++i) {
        total += std::max(suffix[i], prefix[i + width - 1]);
    }
#else
    std::deque<uint32_t> pending;
    for (uint32_t i = 0; i < n; ++i) {
        if (!pending.empty() && pending.front() + width <= i) pending.pop_front();
        while (!pending.empty() && values[pending.back()] <= values[i]) pending.pop_back();
        pending.push_back(i);
        if (i + 1 >= width) total += values[pending.front()];
    }
#endif
    std::cout << total << '\n';
}
