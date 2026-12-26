// Find the minimum length of a segment whose sum reaches 7*n+1.
#include <algorithm>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::size_t;
using std::uint32_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static std::vector<uint32_t> generate(size_t n, bool bursts, uint64_t state) {
    std::vector<uint32_t> values(n);
    for (size_t i = 0; i < n; ++i) {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        if (!bursts) values[i] = 1 + (state >> 54);
        else if ((i + 1) % 64 == 0) values[i] = 1024 + (state >> 54);
        else values[i] = 1 + (state >> 61);
    }
    return values;
}

static size_t shortest(const std::vector<uint32_t>& values) {
    const size_t n = values.size();
    const uint64_t target = 7 * n + 1;
    size_t best = n + 1;
#ifdef PREFIX
    std::vector<uint64_t> prefix(n + 1);
    for (size_t i = 0; i < n; ++i) prefix[i + 1] = prefix[i] + values[i];
    for (size_t left = 0; left < n; ++left) {
        auto start = prefix.begin() + left;
        auto end = std::lower_bound(start + 1, prefix.end(), *start + target);
        if (end != prefix.end()) best = std::min(best, static_cast<size_t>(end - start));
    }
#else
    size_t left = 0;
    uint64_t sum = 0;
    for (size_t right = 0; right < n; ++right) {
        sum += values[right];
        while (sum >= target) {
            best = std::min(best, right + 1 - left);
            sum -= values[left++];
        }
    }
#endif
    return best <= n ? best : 0;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, seed;
    std::string order;
    if (!number(n) || !(std::cin >> order) || !number(seed) ||
        !n || n > 524288 || (order != "random" && order != "bursts")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    const auto values = generate(n, order == "bursts", seed);
    std::cout << shortest(values) << '\n';
}
