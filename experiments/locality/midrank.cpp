// Find the lower median of a sequence of fixed-width integer keys.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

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
    uint32_t n, width, state;
    if (!number(n) || !number(width) || !number(state) ||
        n < 1 || n > 524288 || width < 1 || width > 32) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> keys(n);
    for (auto& key : keys) {
        state = state * 1664525u + 1013904223u;
        key = state >> (32 - width);
    }
    const auto middle = keys.begin() + (n - 1) / 2;
#ifdef SELECT
    std::nth_element(keys.begin(), middle, keys.end());
#else
    std::sort(keys.begin(), keys.end());
#endif
    std::cout << *middle << '\n';
}
