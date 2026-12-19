// Count subsets of distinct positions, including ties at the budget.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <span>
#include <string>
#include <vector>

using std::size_t;
using std::uint64_t;

static bool read_number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

static std::vector<uint64_t> sums(std::span<const uint64_t> weights) {
    std::vector<uint64_t> a;
    a.reserve(size_t{1} << weights.size());
    a.push_back(0);
#ifdef MERGE
    std::vector<uint64_t> b;
    b.reserve(size_t{1} << weights.size());
#endif
    for (auto w : weights) {
        const size_t m = a.size();
#ifdef MERGE
        b.clear();
        size_t i = 0, j = 0;
        // A nonnegative shift keeps j <= i, even with repeated sums.
        while (i < m) {
            if (a[i] <= a[j] + w) b.push_back(a[i++]);
            else b.push_back(a[j++] + w);
        }
        while (j < m) b.push_back(a[j++] + w);
        a.swap(b);
#else
        for (size_t i = 0; i < m; ++i) a.push_back(a[i] + w);
#endif
    }
    return a;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, budget;
    if (!read_number(n) || n < 1 || n > 40 || !read_number(budget) || budget > n * UINT32_MAX) return 1;
    std::vector<uint64_t> weights(n);
    for (auto& w : weights) {
        if (!read_number(w) || w > UINT32_MAX) return 1;
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const auto all = std::span(weights);
    auto left = sums(all.first(n / 2));
    auto right = sums(all.subspan(n / 2));
    uint64_t count = 0;
#ifdef MERGE
    size_t j = right.size();
    for (auto x : left) {
        while (j && x + right[j - 1] > budget) --j;
        count += j;
    }
#else
    std::sort(right.begin(), right.end());
    for (auto x : left) {
        if (x <= budget)
            count += std::upper_bound(right.begin(), right.end(), budget - x) - right.begin();
    }
#endif
    std::cout << count << '\n';
}
