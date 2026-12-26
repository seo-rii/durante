// Place each value through a pair of permutations and sum weighted positions.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <utility>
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

static std::vector<uint32_t> permutation(uint32_t n, uint32_t width, uint64_t& state) {
    std::vector<uint32_t> values(n);
    std::iota(values.begin(), values.end(), 0u);
    for (uint32_t start = 0; start < n; start += width) {
        for (uint32_t size = std::min(width, n - start); size > 1; --size) {
            state = state * 6364136223846793005ULL + 1442695040888963407ULL;
            const uint32_t j = ((state >> 32) * size) >> 32;
            std::swap(values[start + size - 1], values[start + j]);
        }
    }
    return values;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t count, state;
    std::string mode;
    if (!number(count) || !(std::cin >> mode) || !number(state) ||
        count < 2 || count > 1048576 || (mode != "random" && mode != "local")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t width = mode == "local" ? 256 : n;
    const auto order = permutation(n, width, state);
    auto dest = permutation(n, width, state);
    if (order == dest) std::swap(dest[0], dest[1]);

    std::vector<uint32_t> placed(n);
#ifdef INVERSE
    std::vector<uint32_t> inverse(n);
    for (uint32_t i = 0; i < n; ++i) inverse[order[i]] = i;
    for (uint32_t key = 0; key < n; ++key) placed[dest[key]] = inverse[key] + 1;
#else
    for (uint32_t i = 0; i < n; ++i) placed[dest[order[i]]] = i + 1;
#endif
    uint64_t total = 0;
    for (uint32_t p = 0; p < n; ++p) total += uint64_t(p + 1) * placed[p];
    std::cout << total << '\n';
}
