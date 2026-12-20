// Count distinct positive subset sums up to the given limit.
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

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
    uint64_t n, limit, state;
    std::string order;
    if (!number(n) || !number(limit) || !(std::cin >> order) || !number(state) ||
        !n || n > 256 || !limit || limit > 131071 ||
        (order != "dense" && order != "sparse")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef PACKED
    std::vector<uint64_t> reachable(limit / 64 + 1);
#else
    std::vector<std::uint8_t> reachable(limit + 1);
#endif
    reachable[0] = 1;
    const bool sparse = order == "sparse";
    for (uint64_t i = 0; i < n; ++i) {
        state = state * 6364136223846793005ULL + 1;
        const uint64_t weight = sparse ? ((state >> 59) + 1) * 64 : (state >> 53) + 1;
        // Descending updates use this item at most once.
#ifdef PACKED
        const uint64_t whole = weight / 64, shift = weight % 64;
        for (uint64_t dst = reachable.size(); dst > whole;) {
            --dst;
            const uint64_t src = dst - whole;
            uint64_t bits = reachable[src] << shift;
            if (shift && src) bits |= reachable[src - 1] >> (64 - shift);
            reachable[dst] |= bits;
        }
#else
        for (uint64_t s = limit; s >= weight; --s) reachable[s] |= reachable[s - weight];
#endif
    }

#ifdef PACKED
    // All shifts move upward, so discard excess bits only after the last item.
    reachable.back() &= UINT64_MAX >> (63 - limit % 64);
    uint64_t answer = 0;
    for (uint64_t word : reachable) answer += std::popcount(word);
    --answer;  // Exclude the empty subset.
#else
    const auto answer = std::accumulate(reachable.begin() + 1, reachable.end(), uint64_t{0});
#endif
    std::cout << answer << '\n';
}
