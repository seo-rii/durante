// Sum squared excesses over several limits. Define MASK for unsigned selection.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;
using std::uint64_t;

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[2];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t n = header[0], q = header[1];
    if (!n || !q || uint64_t(n) * q > (1u << 24)) return 1;

    std::vector<uint32_t> values(n), limits(q);
    if (!std::cin.read(reinterpret_cast<char*>(values.data()), n * sizeof(uint32_t)) ||
        !std::cin.read(reinterpret_cast<char*>(limits.data()), q * sizeof(uint32_t))) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;

    uint64_t sum = 0;
    for (uint32_t limit : limits) {
        for (uint32_t x : values) {
#ifdef MASK
            const uint32_t d = (x - limit) & (0u - uint32_t(x > limit));
            sum += uint64_t(d) * d;
#else
            if (x > limit) {
                const uint32_t d = x - limit;
                sum += uint64_t(d) * d;
            }
#endif
        }
    }
    std::cout << sum << '\n';
}
