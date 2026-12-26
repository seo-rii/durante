// Find the largest sum of a nonempty contiguous slice.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::int64_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static std::vector<int32_t> generate(uint64_t n, bool runs, uint64_t state) {
    std::vector<int32_t> values(n);
    bool negative = false;
    for (uint64_t i = 0; i < n; ++i) {
        state *= 6364136223846793005ULL;
        if (!runs || i % 64 == 0) negative = state >> 63;
        const int32_t magnitude = (1 << 30) - static_cast<int32_t>((state >> 33) & 0x3fffffff);
        values[i] = negative ? -magnitude : magnitude;
    }
    return values;
}

static int64_t best_sum(const std::vector<int32_t>& values) {
    int64_t best = values.front();
#ifdef PREFIX
    int64_t prefix = 0, least = 0;
    for (int32_t value : values) {
        prefix += value;
        best = std::max(best, prefix - least);
        least = std::min(least, prefix);
    }
#else
    int64_t ending = 0;
    for (int32_t value : values) {
        ending = std::max<int64_t>(ending, 0) + value;
        best = std::max(best, ending);
    }
#endif
    return best;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, seed;
    std::string order;
    if (!number(n) || !(std::cin >> order) || !number(seed) ||
        !n || n > 4194304 || (order != "mixed" && order != "runs")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    const auto values = generate(n, order == "runs", seed);
    std::cout << best_sum(values) << '\n';
}
