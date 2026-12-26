// Count all-one squares by the position of their lower right corner.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, state;
    std::string order;
    if (!number(n) || !(std::cin >> order) || !number(state) ||
        !n || n > 4096 || (order != "bits" && order != "runs")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef TABLE
    const uint64_t stride = n + 1;
#else
    const uint64_t stride = 0;
#endif
    std::vector<uint32_t> dp(n * stride + n + 1);
    const uint64_t mask = order == "runs" ? 31 : 0;
    uint64_t total = 0;
    for (uint64_t i = 0; i < n; ++i) {
        const uint64_t prev = i * stride, curr = prev + stride;
        uint32_t diagonal = 0;
        for (uint64_t j = 1; j <= n; ++j) {
            if (((j - 1) & mask) == 0) {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
            }
            const uint32_t above = dp[prev + j];
            const uint32_t left = dp[curr + j - 1];
            const uint32_t side = (state >> 63) ? 0 : 1 + std::min({above, left, diagonal});
            dp[curr + j] = side;
            total += side;
            diagonal = above;
        }
    }
    std::cout << total << '\n';
}
