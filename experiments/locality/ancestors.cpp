// Answer an online stream of k-th ancestor queries on an immutable parent table.
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, queries, distance, seed, shuffled;
    if (!read_number(n) || !read_number(queries) || !read_number(distance) ||
        !read_number(seed) || !read_number(shuffled) || !std::has_single_bit(n) ||
        n > 262144 || !queries || queries > 65536 || !std::has_single_bit(distance) ||
        distance > 256 || shuffled > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto slot = [=](uint32_t i) {
        if (!shuffled) return i;
        uint32_t x = (2654435761u * i + seed) & (n - 1);
        return ((x ^ (x >> 9)) * 2246822507u) & (n - 1);
    };
#ifdef LIFT
    const uint32_t levels = std::bit_width(distance);
#else
    const uint32_t levels = 1;
#endif
    std::vector<uint32_t> up(n * levels), label(n);
    for (uint32_t i = 0; i < n; ++i) {
        uint32_t at = slot(i);
        label[at] = i;
        up[at] = slot(i % 512 ? i - 1 : 0);
    }
#ifdef LIFT
    for (uint32_t j = 1; j < levels; ++j) {
        const uint32_t* last = up.data() + (j - 1) * n;
        for (uint32_t i = 0; i < n; ++i) up[j * n + i] = last[last[i]];
    }
#endif
    uint32_t state = seed, answer = 0, roots = 0;
    std::uint64_t total = 0;
    for (uint32_t i = 0; i < queries; ++i) {
        state = 1103515245u * state + 12345u;
        uint32_t at = slot(((state >> 14) ^ answer) & (n - 1));
        uint32_t code = (40503u * i + seed) & 65535;
        uint32_t steps = 1 + ((code ^ (code >> 7)) & (distance - 1));
#ifdef LIFT
        for (uint32_t level = 0; steps; ++level, steps >>= 1) {
            if (steps & 1) at = up[level * n + at];
        }
#else
        for (uint32_t j = 0; j < steps; ++j) at = up[at];
#endif
        answer = label[at];
        roots += answer == 0;
        total += std::uint64_t(i + 1) * answer;
    }
    std::cout << roots << ' ' << total << '\n';
}
