// Count all subarrays whose maximum is at most the query limit.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint8_t;
using std::uint32_t;
using std::uint64_t;

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[2];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t n = header[0], q = header[1];
    if (!n || !q || uint64_t(n) * q > (1u << 24)) return 1;
    std::vector<uint8_t> values(n), limits(q);
    if (!std::cin.read(reinterpret_cast<char*>(values.data()), n) ||
        !std::cin.read(reinterpret_cast<char*>(limits.data()), q)) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;

    uint64_t answer = 0;
    for (uint8_t limit : limits) {
#ifdef SEGMENTS
        uint32_t left = 0;
        for (uint32_t i = 0; i < n; ++i) {
            if (values[i] > limit) {
                const uint64_t length = i - left;
                answer += length * (length + 1) / 2;
                left = i + 1;
            }
        }
        const uint64_t tail = n - left;
        answer += tail * (tail + 1) / 2;
#else
        uint32_t length = 0;
        for (uint8_t x : values) {
            length = x <= limit ? length + 1 : 0;
            answer += length;
        }
#endif
    }
    std::cout << answer << '\n';
}
