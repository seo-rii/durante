// Evaluate a bytecode tape with one 32-bit accumulator.
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>

using std::uint32_t;

static bool number(uint32_t& value) {
    std::string s;
    if (!(std::cin >> s)) return false;
    const char* end = s.data() + s.size();
    auto [p, error] = std::from_chars(s.data(), end, value);
    return error == std::errc{} && p == end;
}

#ifdef TABLE
#define HANDLER static __attribute__((noinline))
#else
#define HANDLER static inline
#endif
HANDLER uint32_t add(uint32_t x) { return x + 0x9e3779b9u; }
HANDLER uint32_t toggle(uint32_t x) { return x ^ 0xa5a5a5a5u; }
HANDLER uint32_t multiply(uint32_t x) { return x * 33u; }
HANDLER uint32_t rotate(uint32_t x) { return std::rotl(x, 7); }
HANDLER uint32_t subtract(uint32_t x) { return x - 0x6d2b79f5u; }
HANDLER uint32_t invert(uint32_t x) { return ~x; }
HANDLER uint32_t fold(uint32_t x) { return x ^ (x >> 16); }
HANDLER uint32_t reverse_bytes(uint32_t x) { return __builtin_bswap32(x); }

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t repeats, x;
    std::string tape;
    if (!number(repeats) || !number(x) || !(std::cin >> tape) ||
        repeats == 0 || repeats > 96 || tape.size() > 32768) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    for (char c : tape) {
        if (c < '0' || c > '7') return 1;
    }

#ifdef TABLE
    static constexpr uint32_t (*handlers[])(uint32_t) = {
        add, toggle, multiply, rotate, subtract, invert, fold, reverse_bytes
    };
#endif
    for (uint32_t r = 0; r < repeats; ++r) {
        for (char c : tape) {
#ifdef TABLE
            x = handlers[c - '0'](x);
#else
            switch (c) {
                case '0': x = add(x); break;
                case '1': x = toggle(x); break;
                case '2': x = multiply(x); break;
                case '3': x = rotate(x); break;
                case '4': x = subtract(x); break;
                case '5': x = invert(x); break;
                case '6': x = fold(x); break;
                case '7': x = reverse_bytes(x); break;
                default: return 1;
            }
#endif
        }
    }
    std::cout << x << '\n';
}
