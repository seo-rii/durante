// Sum gaps as a permutation removes points from a doubly linked line.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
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
    uint64_t count, state;
    std::string order;
    if (!number(count) || !(std::cin >> order) || !number(state) ||
        !count || count > 1048576 || (order != "random" && order != "local")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    std::vector<uint32_t> points(n);
    std::iota(points.begin(), points.end(), 1u);
    const uint32_t width = order == "local" ? 256 : n;
    for (uint32_t start = 0; start < n; start += width) {
        for (uint32_t size = std::min(width, n - start); size > 1; --size) {
            state = state * 6364136223846793005ULL + 1442695040888963407ULL;
            const uint32_t j = ((state >> 32) * size) >> 32;
            std::swap(points[start + size - 1], points[start + j]);
        }
    }

#ifdef COLUMNS
    std::vector<uint32_t> previous(n + 2), next(n + 2);
    for (uint32_t i = 1; i <= n; ++i) {
        previous[i] = i - 1;
        next[i] = i + 1;
    }
#else
    struct Record { uint32_t previous, next; };
    std::vector<Record> records(n + 2);
    for (uint32_t i = 1; i <= n; ++i) records[i] = {i - 1, i + 1};
#endif
    uint64_t total = 0;
    for (uint32_t x : points) {
#ifdef COLUMNS
        const uint32_t left = previous[x], right = next[x];
        next[left] = right;
        previous[right] = left;
#else
        const auto [left, right] = records[x];
        records[left].next = right;
        records[right].previous = left;
#endif
        total += right - left;
    }
    std::cout << total << '\n';
}
