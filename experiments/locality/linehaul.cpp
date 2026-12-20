// Match two groups of points by rank or by the net flow across each gap.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <cstdlib>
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
    uint32_t n, span, state;
    if (!number(n) || !number(span) || !number(state) || !n || n > 262144 ||
        !span || span > (1u << 21) || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto position = [&state, span]() -> uint32_t {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        return (uint64_t(state) * span) >> 32;
    };
    // A balance fits in a signed 32-bit integer. The sum can approach 2^39.
    uint64_t total = 0;
#ifdef HISTOGRAM
    std::vector<std::int32_t> changes(span);
    for (uint32_t i = 0; i < n; ++i) ++changes[position()];
    for (uint32_t i = 0; i < n; ++i) --changes[position()];
    std::int32_t balance = 0;
    for (auto change : changes) {
        balance += change;
        total += std::abs(balance);
    }
#else
    std::vector<uint32_t> left(n), right(n);
    for (auto& x : left) x = position();
    for (auto& x : right) x = position();
    std::sort(left.begin(), left.end());
    std::sort(right.begin(), right.end());
    for (uint32_t i = 0; i < n; ++i) {
        const auto x = left[i], y = right[i];
        total += x < y ? y - x : x - y;
    }
#endif
    std::cout << total << '\n';
}
