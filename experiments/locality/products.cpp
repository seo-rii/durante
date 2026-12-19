// Range sums over two vectors of unsigned 32-bit values.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;
using std::uint64_t;

enum Mode : uint32_t { Dot, Branch, Mask, Gap };

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[3];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t mode = header[0], n = header[1], q = header[2];
    if (mode > Gap || !n || n > 524288 || !q || q > 16384) return 1;

    std::vector<uint32_t> x(n), y(n), ranges(2 * q);
    for (auto* v : {&x, &y, &ranges}) {
        if (!std::cin.read(reinterpret_cast<char*>(v->data()), v->size() * sizeof(uint32_t))) return 1;
    }
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;

    uint64_t visits = 0, answer = 0;
    for (uint32_t k = 0; k < q; ++k) {
        const uint32_t left = ranges[2 * k], right = ranges[2 * k + 1];
        if (left >= right || right > n) return 1;
        visits += right - left;
        if (visits > (1u << 25)) return 1;

        uint64_t sum = 0;
        if (mode == Dot) {
            for (uint32_t i = left; i < right; ++i) {
                sum += uint64_t(x[i]) * y[i];
            }
        } else if (mode == Branch) {
            for (uint32_t i = left; i < right; ++i) {
                if (x[i] > y[i]) sum += uint64_t(x[i] - y[i]) * y[i];
            }
        } else if (mode == Mask) {
            for (uint32_t i = left; i < right; ++i) {
                const uint32_t d = (x[i] - y[i]) & (0u - uint32_t(x[i] > y[i]));
                sum += uint64_t(d) * y[i];
            }
        } else {
            for (uint32_t i = left; i < right; ++i) {
                const uint32_t d = (x[i] - y[i]) & (0u - uint32_t(x[i] > y[i]));
                sum += d;
            }
        }
        answer += (k + 1) * sum;
    }
    std::cout << answer << '\n';
}
