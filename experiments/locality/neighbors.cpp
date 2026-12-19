// Find the first departure at or after each requested time.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <set>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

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
    uint32_t n, q, seed, shuffled;
    if (!read_number(n) || !read_number(q) || !read_number(seed) || !read_number(shuffled) ||
        n == 0 || n > 524288 || !std::has_single_bit(q) || q < 2 || q > 262144 || shuffled > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> departures(n);
    for (uint32_t i = 0; i < n; ++i)
        departures[i] = 8 * i + 2 + ((seed + i * 2654435761u) >> 30);
#ifdef TREE
    std::set<uint32_t> index(departures.begin(), departures.end());
#endif
    std::vector<uint32_t> requests(q);
    for (uint32_t i = 0; i < q; ++i) {
        const uint32_t rank = shuffled ? (((i ^ (i >> 9)) * 2246822519u + seed) & (q - 1)) : i;
        requests[i] = (uint64_t{8 * n} * rank) / (q - 1);
    }

    uint32_t exact = 0, missed = 0;
    uint64_t wait = 0;
    for (uint32_t i = 0; i < q; ++i) {
        const uint32_t t = requests[i];
#ifdef TREE
        auto it = index.lower_bound(t);
        const bool found = it != index.end();
#else
        auto it = std::lower_bound(departures.begin(), departures.end(), t);
        const bool found = it != departures.end();
#endif
        if (found) {
            exact += *it == t;
            wait += uint64_t{i + 1} * (*it - t);
        } else {
            ++missed;
        }
    }
    std::cout << exact << ' ' << missed << ' ' << wait << '\n';
}
