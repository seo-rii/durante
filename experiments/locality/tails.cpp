// Strictly increasing subsequence length at every endpoint.
#include <algorithm>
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
    uint32_t n, ranks, seed, shuffled;
    if (!read_number(n) || !read_number(ranks) || !read_number(seed) || !read_number(shuffled) ||
        !std::has_single_bit(n) || n > 1048576 || !std::has_single_bit(ranks) ||
        ranks > 65536 || ranks > n || shuffled > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const unsigned shift = std::countr_zero(n) - std::countr_zero(ranks);
#ifdef FENWICK
    std::vector<uint32_t> tree(ranks + 1);
#else
    std::vector<uint32_t> tails;
    tails.reserve(ranks);
#endif
    uint32_t best = 0, count = 0;
    std::uint64_t checksum = 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint32_t x = i;
        if (shuffled) {
            x = (x * 0x7feb352du + seed) & (n - 1);
            x = ((x ^ (x >> 10)) * 0x846ca68bu) & (n - 1);
        }
        const uint32_t rank = x >> shift;
#ifdef FENWICK
        uint32_t previous = 0;
        for (uint32_t j = rank; j; j &= j - 1)
            previous = std::max(previous, tree[j]);
        const uint32_t length = previous + 1;
        for (uint32_t j = rank + 1; j <= ranks; j += j & -j)
            tree[j] = std::max(tree[j], length);
#else
        auto pos = std::lower_bound(tails.begin(), tails.end(), rank);
        const uint32_t length = static_cast<uint32_t>(pos - tails.begin()) + 1;
        if (pos == tails.end())
            tails.push_back(rank);
        else
            *pos = rank;
#endif
        if (length > best) {
            best = length;
            count = 0;
        }
        count += length == best;
        checksum += std::uint64_t(i + 1) * length;
    }
    std::cout << best << ' ' << count << ' ' << checksum << '\n';
}
