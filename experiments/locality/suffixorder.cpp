// Sort cyclic rotations by doubling the prefix length at every step.
#include <algorithm>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <utility>
#include <vector>

using std::size_t;
using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

#ifdef COUNTING
template <class Key>
static void counting_sort(const std::vector<size_t>& input, std::vector<size_t>& output,
                          std::vector<size_t>& counts, size_t classes, Key key) {
    std::fill_n(counts.begin(), classes, 0);
    for (size_t i : input) ++counts[key(i)];
    std::exclusive_scan(counts.begin(), counts.begin() + classes, counts.begin(), size_t{0});
    for (size_t i : input) output[counts[key(i)]++] = i;
}
#endif

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t length, period, state;
    if (!number(length) || !number(period) || !number(state) ||
        !length || length > 65536 || !period || length % period || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const size_t n = length;
    std::vector<size_t> rank(n), order(n), next(n);
    for (size_t i = 0; i < period; ++i) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        rank[i] = state >> 30;
    }
    for (size_t i = period; i < n; ++i) rank[i] = rank[i - period];
    size_t classes = 4;
#ifdef COUNTING
    std::vector<size_t> buffer(n), counts(std::max(n, classes));
#endif
    for (size_t width = 1; width < n; width *= 2) {
        auto second = [&](size_t i) {
            const size_t j = i + width;
            return rank[j < n ? j : j - n];
        };
        auto key = [&](size_t i) { return std::pair{rank[i], second(i)}; };
        std::iota(order.begin(), order.end(), size_t{0});
#ifdef COUNTING
        // The stable passes preserve increasing positions within ties.
        counting_sort(order, buffer, counts, classes, second);
        counting_sort(buffer, order, counts, classes, [&](size_t i) { return rank[i]; });
#else
        std::sort(order.begin(), order.end(), [&](size_t a, size_t b) {
            return std::pair{key(a), a} < std::pair{key(b), b};
        });
#endif
        // Equal prefixes share a class, regardless of the position tie break.
        classes = 1;
        next[order[0]] = 0;
        for (size_t i = 1; i < n; ++i) {
            classes += key(order[i - 1]) != key(order[i]);
            next[order[i]] = classes - 1;
        }
        rank.swap(next);
        if (classes == n) break;
    }
    uint64_t total = 0;
    for (size_t i = 0; i < n; ++i) total += uint64_t(i + 1) * (order[i] + 1);
    std::cout << total << '\n';
}
