// Sum an entire line of space-separated unsigned decimal numbers.
#include <charconv>
#include <cinttypes>
#include <cstdio>

using std::uint32_t;
using std::uint64_t;

static bool number(const char*& p, const char* end, uint32_t& value) {
    const char* first = p;
#ifdef FROM_CHARS
    auto result = std::from_chars(first, end, value);
    if (result.ec != std::errc{}) return false;
    p = result.ptr;
#else
    value = 0;
    while (p != end) {
        const unsigned digit = *p - '0';
        if (digit > 9) break;
        value = value * 10 + digit;
        ++p;
    }
#endif
    // The width limit excludes overflow. Only zero itself may begin with zero.
    return p != first && p - first <= 8 && (p - first == 1 || *first != '0');
}

int main() {
    static char input[(8u << 20) + 1];
    const auto size = std::fread(input, 1, sizeof input, stdin);
    if (size == sizeof input || std::ferror(stdin)) return 1;
    const char* p = input;
    const char* end = input + size;
    uint32_t n;
    if (!number(p, end, n) || !n || n > (1u << 20) || p == end || *p++ != '\n') return 1;
    uint64_t sum = 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint32_t value;
        if (!number(p, end, value) || p == end || *p++ != (i + 1 == n ? '\n' : ' ')) return 1;
        sum += value;
    }
    if (p != end) return 1;
    std::printf("%" PRIu64 "\n", sum);
}
