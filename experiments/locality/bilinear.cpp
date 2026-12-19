// Multiply two dense square matrices. Only the right operand can have padding.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

static uint32_t entry(uint32_t offset, uint32_t seed) {
    uint32_t x = (seed + offset) * 0x9e3779b9u;
    x = (x ^ (x >> 16)) * 0x85ebca6bu;
    return x ^ (x >> 13);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, pad, seed;
    if (!read_number(n) || !read_number(pad) || !read_number(seed) ||
        n == 0 || n > 512 || pad > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t stride = n + pad;
    std::vector<uint32_t> a(n * n), b(n * stride), c(n * n);
    for (uint32_t i = 0; i < n; ++i) {
        for (uint32_t j = 0; j < n; ++j) {
            a[i * n + j] = entry(i * n + j, seed);
            b[i * stride + j] = entry(n * n + i * n + j, seed);
        }
    }

    for (uint32_t i = 0; i < n; ++i) {
#ifdef ROW
        for (uint32_t k = 0; k < n; ++k) {
            uint32_t scale = a[i * n + k];
            for (uint32_t j = 0; j < n; ++j)
                c[i * n + j] += scale * b[k * stride + j];
        }
#else
        for (uint32_t j = 0; j < n; ++j) {
            uint32_t sum = 0;
            for (uint32_t k = 0; k < n; ++k)
                sum += a[i * n + k] * b[k * stride + j];
            c[i * n + j] = sum;
        }
#endif
    }

    uint32_t fingerprint = 0, trace = 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint32_t row = 0;
        for (uint32_t j = 0; j < n; ++j)
            row += (2 * j + 3) * c[i * n + j];
        fingerprint += (2 * i + 1) * row;
        trace += c[i * n + i];
    }
    std::cout << fingerprint << ' ' << trace << '\n';
}
