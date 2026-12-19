// Count pairs i < j with key[i] > key[j]. Tied ranks do not count.
#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;
using std::uint64_t;

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t n;
    if (!std::cin.read(reinterpret_cast<char*>(&n), sizeof n) || !n || n > 262144) return 1;
    std::vector<uint32_t> keys(n);
    if (!std::cin.read(reinterpret_cast<char*>(keys.data()), n * sizeof(uint32_t))) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    for (uint32_t x : keys) if (!x || x > n) return 1;

    uint64_t total = 0;
#ifdef FENWICK
    std::vector<uint32_t> tree(n + 1);
    for (auto it = keys.rbegin(); it != keys.rend(); ++it) {
        // The tree contains only ranks to the right of the current rank.
        for (uint32_t i = *it - 1; i; i -= i & -i) total += tree[i];
        for (uint32_t i = *it; i <= n; i += i & -i) ++tree[i];
    }
#else
    std::vector<uint32_t> buffer(n);
    for (uint32_t width = 1; width < n; width *= 2) {
        for (uint32_t begin = 0; begin < n; begin += 2 * width) {
            const uint32_t mid = std::min(begin + width, n);
            const uint32_t end = std::min(begin + 2 * width, n);
            uint32_t i = begin, j = mid, k = begin;
            while (i < mid && j < end) {
                if (keys[i] <= keys[j]) {
                    buffer[k++] = keys[i++];
                } else {
                    total += mid - i;
                    buffer[k++] = keys[j++];
                }
            }
            while (i < mid) buffer[k++] = keys[i++];
            while (j < end) buffer[k++] = keys[j++];
        }
        keys.swap(buffer);
    }
#endif
    std::cout << total << '\n';
}
