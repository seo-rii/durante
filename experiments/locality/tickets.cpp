// Find ticket owners using the cumulative ends of consecutive allocations.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

static uint32_t mix(uint32_t x) {
    x = (x ^ (x >> 16)) * 0x7feb352du;
    x = (x ^ (x >> 15)) * 0x846ca68bu;
    return x ^ (x >> 16);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, q, order, seed;
    if (!number(n) || !number(q) || !number(order) || !number(seed)) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    if (n < 2 || n > (1u << 20) || !std::has_single_bit(n) ||
        q < 64 || q > (1u << 18) || !std::has_single_bit(q) || order > 1) return 1;

    std::vector<uint64_t> ends;
    ends.reserve(n);
    uint64_t end = 0;
    for (uint32_t p = 0; p < n / 2; ++p) {
        uint32_t first = (mix(seed ^ (0x80000000u | p)) % 9) * 8192;
        ends.push_back(end + first);
        end += 65536;
        ends.push_back(end);
    }

    const uint64_t segment = end / 64;
    const uint32_t step = order ? 0x9e3779b9u : 1;
    auto ticket = [=](uint32_t i) {
        uint32_t j = (i * step) & (q - 1);
        return (j / (q / 64)) * segment + (mix(seed ^ j) & (segment - 1));
    };
    uint64_t sum = 0, weighted = 0;
#ifdef SWEEP
    std::vector<std::pair<uint64_t, uint32_t>> queries;
    queries.reserve(q);
    for (uint32_t i = 0; i < q; ++i) queries.emplace_back(ticket(i), i);
    std::sort(queries.begin(), queries.end());
    uint64_t owner = 0;
    for (auto [t, i] : queries) {
        while (ends[owner] <= t) ++owner;
        sum += owner + 1;
        weighted += (owner + 1) * (i + 1);
    }
#else
    for (uint32_t i = 0; i < q; ++i) {
        uint64_t owner = std::upper_bound(ends.begin(), ends.end(), ticket(i)) - ends.begin();
        sum += owner + 1;
        weighted += (owner + 1) * (i + 1);
    }
#endif
    std::cout << sum << ' ' << weighted << '\n';
}
