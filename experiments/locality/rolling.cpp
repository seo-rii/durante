// Sum the maximum of every complete window in a stream of unsigned words.
#include <algorithm>
#include <cstdint>
#include <iostream>

using std::uint32_t;
using std::uint64_t;
constexpr int width = 1024;

static uint32_t step(uint32_t x) {
    return x * 1664525u + 1013904223u;
}

#ifdef BLOCKS
static uint64_t solve(int n, uint32_t x) {
    uint32_t block[width + 1];
    block[width] = 0;
    for (int j = 0; j < width; ++j) {
        block[j] = x;
        x = step(x);
    }
    uint64_t total = *std::max_element(block, block + width);
    for (int first = width; first < n; first += width) {
        for (int j = width - 2; j >= 0; --j)
            block[j] = std::max(block[j], block[j + 1]);
        uint32_t prefix = 0;
        for (int j = 0; j < std::min(width, n - first); ++j) {
            // The previous block's suffix starting at j+1 still survives.
            prefix = std::max(prefix, x);
            total += std::max(prefix, block[j + 1]);
            block[j] = x;
            x = step(x);
        }
    }
    return total;
}
#else
static uint64_t solve(int n, uint32_t x) {
    struct Entry {
        uint32_t value;
        int expires;
    };
    Entry queue[width];
    unsigned head = 0, tail = 0;
    uint64_t total = 0;
    for (int i = 0; i < n; ++i) {
        if (head != tail && queue[head % width].expires == i)
            ++head;
        while (head != tail && queue[(tail - 1) % width].value <= x)
            --tail;
        queue[tail % width] = {x, i + width};
        ++tail;
        if (i >= width - 1)
            total += queue[head % width].value;
        x = step(x);
    }
    return total;
}
#endif

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    std::int64_t seed;
    if (!(std::cin >> n >> seed) || n < width || n > 14000000 || seed < 0 || seed > UINT32_MAX)
        return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    std::cout << solve(n, static_cast<uint32_t>(seed)) << '\n';
}
