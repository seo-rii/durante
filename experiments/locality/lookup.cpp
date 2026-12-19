// Greatest key at most each query. Define VECTOR to search a sorted vector.
#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <iterator>
#include <set>
#include <span>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool read_words(std::span<uint32_t> words) {
    if (!std::cin.read(reinterpret_cast<char*>(words.data()), words.size_bytes())) return false;
    if constexpr (std::endian::native != std::endian::little) {
        for (auto& word : words) {
            const auto* p = reinterpret_cast<const unsigned char*>(&word);
            word = uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
        }
    }
    return true;
}

int main() {
    std::ios::sync_with_stdio(false);
    uint32_t header[2];
    if (!read_words(header)) return 1;
    const auto [n, q] = header;
    if (!n || n > 1048576 || !q || q > 1048576) return 1;
    std::vector<uint32_t> keys(n), queries(q);
    if (!read_words(keys) || !read_words(queries)) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;

#ifdef VECTOR
    std::sort(keys.begin(), keys.end());
    const auto& index = keys;
#else
    const std::set<uint32_t> index(keys.begin(), keys.end());
#endif
    uint64_t sum = 0;
    for (uint32_t i = 0; i < q; ++i) {
#ifdef VECTOR
        auto it = std::upper_bound(index.begin(), index.end(), queries[i]);
#else
        auto it = index.upper_bound(queries[i]);
#endif
        const uint32_t answer = it == index.begin() ? 0 : *std::prev(it);
        sum += uint64_t(i + 1) * answer;
    }
    std::cout << sum << '\n';
}
