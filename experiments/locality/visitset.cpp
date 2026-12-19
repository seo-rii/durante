// Count distinct vertex IDs from a xorshift32 stream.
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
    uint32_t n, k, state;
    if (!read_number(n) || !read_number(k) || !read_number(state) ||
        n < 1 || n > 524288 || !std::has_single_bit(k) || k > 16777216 || state == 0) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef PACKED
    const auto words = (k + 31) / 32;
#else
    const auto words = k;
#endif
    auto* seen = static_cast<uint32_t*>(std::calloc(words, sizeof(uint32_t)));
    if (!seen) return 1;
    uint32_t count = 0;
    for (uint32_t i = 0; i < n; ++i) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        const auto v = state & (k - 1);
#ifdef PACKED
        auto& word = seen[v >> 5];
        const auto mask = uint32_t{1} << (v & 31);
        count += (word & mask) == 0;
        word |= mask;
#else
        count += seen[v] == 0;
        seen[v] = 1;
#endif
    }
    std::free(seen);
    std::cout << count << '\n';
}
