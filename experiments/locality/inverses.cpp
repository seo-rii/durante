// Compute reciprocal checksums, preserving zero entries.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int64_t;
using std::uint32_t;
using std::uint64_t;

constexpr uint64_t prime = 754974721;

static bool number(uint32_t& value) {
    std::string s;
    if (!(std::cin >> s)) return false;
    const char* end = s.data() + s.size();
    auto [p, error] = std::from_chars(s.data(), end, value);
    return error == std::errc{} && p == end;
}

static uint64_t reciprocal(uint64_t x) {
    // Each remainder is its corresponding coefficient times x modulo prime.
    int64_t a = prime, b = x, u = 0, v = 1;
    while (b != 0) {
        const int64_t q = a / b;
        const int64_t r = a % b, w = u - q * v;
        a = b;
        b = r;
        u = v;
        v = w;
    }
    return u < 0 ? u + int64_t(prime) : u;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, mode, state;
    if (!number(n) || !number(mode) || !number(state) || n == 0 || n > 196608 || mode > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint64_t> values(n);
    for (auto& x : values) {
        state = state * 1664525u + 1013904223u;
        if ((state & 31u) != 0)
            x = mode == 0 ? 1 + ((state >> 5) & 3u) : 1 + state % (prime - 1);
    }

#ifdef BATCH
    std::vector<uint64_t> prefix(n);
    uint64_t product = 1;
    for (uint32_t i = 0; i < n; ++i) {
        prefix[i] = product;
        if (values[i]) product = product * values[i] % prime;
    }
    uint64_t inv = reciprocal(product);
    for (uint32_t i = n; i > 0; --i) {
        const uint64_t x = values[i - 1];
        if (!x) continue;
        values[i - 1] = prefix[i - 1] * inv % prime;
        inv = inv * x % prime;
    }
#else
    for (auto& x : values) {
        if (x) x = reciprocal(x);
    }
#endif

    uint64_t total = 0, weighted = 0;
    for (uint32_t i = 0; i < n; ++i) {
        total += values[i];
        weighted += values[i] * (i + 1);
    }
    std::cout << total << ' ' << weighted << '\n';
}
