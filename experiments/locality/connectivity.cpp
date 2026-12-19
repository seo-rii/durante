// Connect equal-sized blocks as stations open. Sum the indices of successful queries.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <utility>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool read_number(uint32_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

static uint32_t root(std::vector<uint32_t>& parent, uint32_t v) {
    while (parent[v] != v) {
#ifdef HALVE
        parent[v] = parent[parent[v]];
#endif
        v = parent[v];
    }
    return v;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, state;
    if (!read_number(n) || !read_number(state) || n < 1 || n > 131072) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> parent(n), size(n, 1);
    std::iota(parent.begin(), parent.end(), 0u);
    auto sample = [&](uint32_t t) {
        state = state * 1664525u + 1013904223u;
        return uint32_t((uint64_t(state) * t) >> 32);
    };
    uint64_t answer = 0;
    uint32_t query = 0;
    for (uint32_t t = 1; t <= n; ++t) {
        // Each trailing zero completes one more pair of adjacent blocks.
        for (uint32_t w = 1; (t & w) == 0; w *= 2) {
            auto left = root(parent, t - 2 * w);
            auto right = root(parent, t - w);
            if (size[left] < size[right]) std::swap(left, right);
            parent[right] = left;
            size[left] += size[right];
        }
        for (int j = 0; j < 16; ++j) {
            const auto a = root(parent, sample(t));
            const auto b = root(parent, sample(t));
            ++query;
            if (a == b) answer += query;
        }
    }
    std::cout << answer << '\n';
}
