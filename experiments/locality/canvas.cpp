// Restore rectangle coverage from signed corner increments.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string s;
    if (!(std::cin >> s)) return false;
    const char* end = s.data() + s.size();
    auto [p, error] = std::from_chars(s.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, k, pad, state;
    if (!number(n) || !number(k) || !number(pad) || !number(state) ||
        !n || n > 2048 || k > 1024 || pad > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    // Keep a zero row above the canvas. Padding never holds a corner.
    const uint32_t stride = n + pad;
    std::vector<int32_t> grid((n + 1) * stride);
    auto coordinate = [&]() {
        state = state * 1664525u + 1013904223u;
        return (state >> 16) % n;
    };
    auto add = [&](uint32_t y, uint32_t x, int32_t delta) {
        if (y < n && x < n) grid[(y + 1) * stride + x] += delta;
    };
    for (uint32_t r = 0; r < k; ++r) {
        uint32_t y0 = coordinate(), y1 = coordinate();
        uint32_t x0 = coordinate(), x1 = coordinate();
        if (y0 > y1) std::swap(y0, y1);
        if (x0 > x1) std::swap(x0, x1);
        add(y0, x0, 1);
        add(y0, x1 + 1, -1);
        add(y1 + 1, x0, -1);
        add(y1 + 1, x1 + 1, 1);
    }

    for (uint32_t y = 1; y <= n; ++y) {
        int32_t row = 0;
        for (uint32_t x = 0; x < n; ++x) {
            const uint32_t i = y * stride + x;
            row += grid[i];
#ifdef FUSED
            grid[i] = row + grid[i - stride];
#else
            grid[i] = row;
#endif
        }
    }
#ifndef FUSED
    for (uint32_t x = 0; x < n; ++x) {
        int32_t column = 0;
        for (uint32_t y = 1; y <= n; ++y) {
            const uint32_t i = y * stride + x;
            column += grid[i];
            grid[i] = column;
        }
    }
#endif

    uint64_t squares = 0, weighted = 0;
    for (uint32_t y = 0; y < n; ++y) {
        for (uint32_t x = 0; x < n; ++x) {
            const uint64_t value = grid[(y + 1) * stride + x];
            squares += value * value;
            weighted += value * (1 + y * n + x);
        }
    }
    std::cout << squares << ' ' << weighted << '\n';
}
