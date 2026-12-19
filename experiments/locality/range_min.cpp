// Minimum over each half-open range of an immutable array of unsigned words.
#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;
using std::uint64_t;
using std::vector;

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[2];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const auto [n, q] = header;
    if (!n || n > 524288 || !q || q > 250000) return 1;
    vector<uint32_t> data(n + 2 * q);
    if (!std::cin.read(reinterpret_cast<char*>(data.data()), data.size() * sizeof(uint32_t))) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;

#ifdef SEGMENT
    vector<uint32_t> tree(2 * n);
    std::copy_n(data.begin(), n, tree.begin() + n);
    for (uint32_t i = n - 1; i; --i)
        tree[i] = std::min(tree[2 * i], tree[2 * i + 1]);
    auto query = [&](uint32_t l, uint32_t r) {
        uint32_t value = UINT32_MAX;
        for (l += n, r += n; l < r; l /= 2, r /= 2) {
            if (l & 1) value = std::min(value, tree[l++]);
            if (r & 1) value = std::min(value, tree[--r]);
        }
        return value;
    };
#else
    vector<vector<uint32_t>> levels;
    levels.emplace_back(data.begin(), data.begin() + n);
    for (uint32_t half = 1; 2 * half <= n; half *= 2) {
        auto& row = levels.emplace_back(n - 2 * half + 1);
        const auto& prev = levels[levels.size() - 2];
        for (uint32_t i = 0; i < row.size(); ++i)
            row[i] = std::min(prev[i], prev[i + half]);
    }
    auto query = [&](uint32_t l, uint32_t r) {
        const auto k = std::bit_width(r - l) - 1;
        return std::min(levels[k][l], levels[k][r - (1u << k)]);
    };
#endif

    uint64_t hash = 14695981039346656037ULL;
    for (uint32_t i = n; i < data.size(); i += 2) {
        const uint32_t l = data[i], r = data[i + 1];
        if (l >= r || r > n) return 1;
        hash = (hash ^ query(l, r)) * 1099511628211ULL;
    }
    std::cout << hash << '\n';
}
