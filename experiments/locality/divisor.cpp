// Print the sum of i * gcd(a_i, b_i) using one-based indices.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cinttypes>
#include <cstdio>

using std::uint32_t;
using std::uint64_t;

static uint32_t divisor(uint32_t a, uint32_t b) {
#ifdef BINARY
    const int shift = std::countr_zero(a | b);
    a >>= std::countr_zero(a);
    do {
        b >>= std::countr_zero(b);
        if (a > b) std::swap(a, b);
        b -= a;
    } while (b);
    return a << shift;
#else
    while (b) {
        uint32_t r = a % b;
        a = b;
        b = r;
    }
    return a;
#endif
}

int main() {
    static char input[(2 << 20) + 1];
    const auto length = std::fread(input, 1, sizeof input, stdin);
    if (length == sizeof input || std::ferror(stdin)) return 1;
    const char *p = input, *end = p + length;
    auto skip = [&]() {
        while (p < end && (*p == ' ' || *p == '\n' || *p == '\t' || *p == '\r' || *p == '\f')) ++p;
    };
    auto number = [&](uint32_t& value) {
        skip();
        auto result = std::from_chars(p, end, value);
        p = result.ptr;
        return result.ec == std::errc{} && value != 0;
    };
    uint32_t n;
    if (!number(n) || n > 65536) return 1;
    uint64_t checksum = 0;
    for (uint32_t i = 1; i <= n; ++i) {
        uint32_t a, b;
        if (!number(a) || !number(b)) return 1;
        checksum += uint64_t{i} * divisor(a, b);
    }
    skip();
    if (p != end) return 1;
    std::printf("%" PRIu64 "\n", checksum);
}
