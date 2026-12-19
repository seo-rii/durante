// Count nonempty binary prefixes, with all keys padded to 32 bits.
#include <algorithm>
#include <array>
#include <bit>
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
        n > 262144 || width < 1 || width > 32) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> keys;
    keys.reserve(n);
    for (uint32_t i = 0; i < n; ++i) {
        state = state * 1664525u + 1013904223u;
        keys.push_back(state >> (32 - width));
    }
#ifdef SORTED
    std::sort(keys.begin(), keys.end());
    uint32_t count = n ? 32u : 0u;
    for (uint32_t i = 1; i < n; ++i)
        count += std::bit_width(keys[i] ^ keys[i - 1]);
    std::cout << count << '\n';
#else
    std::vector<std::array<uint32_t, 2>> tree;
    tree.reserve(1 + 32 * n);
    tree.push_back({});
    for (uint32_t key : keys) {
        uint32_t node = 0;
        for (int shift = 31; shift >= 0; --shift) {
            uint32_t bit = (key >> shift) & 1;
            uint32_t child = tree[node][bit];
            if (child == 0) {
                child = tree.size();
                tree[node][bit] = child;
                tree.push_back({});
            }
            node = child;
        }
    }
    std::cout << tree.size() - 1 << '\n';
#endif
}
