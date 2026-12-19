// Long single-threaded workloads for the ordinary native timing study.
#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <vector>

using std::uint32_t;

static uint32_t queens(uint32_t board, uint32_t columns, uint32_t left, uint32_t right) {
    if (columns == board)
        return 1;
    uint32_t free = board & ~(columns | left | right);
    uint32_t total = 0;
    while (free) {
        uint32_t bit = free & -free;
        free ^= bit;
        total += queens(board, columns | bit, (left | bit) << 1, (right | bit) >> 1);
    }
    return total;
}

static uint32_t prime_count(uint32_t n) {
    std::vector<std::uint8_t> prime(n + 1, 1);
    prime[0] = prime[1] = 0;
    for (uint32_t p = 2; p * p <= n; ++p)
        if (prime[p])
            for (uint32_t k = p * p; k <= n; k += p)
                prime[k] = 0;
    return static_cast<uint32_t>(std::count(prime.begin(), prime.end(), 1));
}

// Only the order of the two inner loops changes between the two runs.
static uint32_t matrix(uint32_t n, bool contiguous) {
    std::vector<uint32_t> a(n * n), b(n * n), c(n * n);
    for (uint32_t i = 0; i < n; ++i)
        for (uint32_t j = 0; j < n; ++j) {
            a[i * n + j] = 1 + (17 * i + 19 * j) % 251;
            b[i * n + j] = 1 + (23 * i + 29 * j) % 241;
        }
    if (contiguous) {
        for (uint32_t i = 0; i < n; ++i)
            for (uint32_t k = 0; k < n; ++k)
                for (uint32_t j = 0; j < n; ++j)
                    c[i * n + j] += a[i * n + k] * b[k * n + j];
    } else {
        for (uint32_t i = 0; i < n; ++i)
            for (uint32_t j = 0; j < n; ++j)
                for (uint32_t k = 0; k < n; ++k)
                    c[i * n + j] += a[i * n + k] * b[k * n + j];
    }
    uint32_t checksum = 0;
    for (uint32_t i = 0; i < n; ++i)
        for (uint32_t j = 0; j < n; ++j)
            checksum += c[i * n + j] * (i + 1) * (j + 1);
    return checksum;
}

static uint32_t subset_zeta(uint32_t n) {
    const uint32_t size = 1u << n;
    std::vector<uint32_t> f(size);
    for (uint32_t mask = 0; mask < size; ++mask) {
        uint32_t bits = std::popcount(mask);
        f[mask] = bits * bits;
    }
    for (uint32_t bit = 1; bit < size; bit <<= 1)
        for (uint32_t base = 0; base < size; base += 2 * bit)
            for (uint32_t j = base; j < base + bit; ++j)
                f[j + bit] += f[j];
    return std::accumulate(f.begin(), f.end(), uint32_t{0});
}

static uint32_t partitions(uint32_t n) {
    std::vector<uint32_t> p(n + 1);
    p[0] = 1;
    for (uint32_t i = 1; i <= n; ++i) {
        for (uint32_t k = 1; ; ++k) {
            uint32_t lo = k * (3 * k - 1) / 2;
            if (lo > i)
                break;
            uint32_t hi = lo + k;
            uint32_t pair = p[i - lo] + (hi <= i ? p[i - hi] : 0);
            p[i] += (k & 1) ? pair : -pair;
        }
    }
    return p[n];
}

int main() {
    constexpr int limits[] = {15, 64'000'000, 1024, 1024, 25, 650'000};
    int mode, size;
    char extra;
    if (!(std::cin >> mode >> size) || (std::cin >> extra)
        || mode < 0 || mode >= 6 || size < 1 || size > limits[mode])
        return 1;
    const auto n = static_cast<uint32_t>(size);
    uint32_t result;
    switch (mode) {
    case 0: result = queens((1u << n) - 1, 0, 0, 0); break;
    case 1: result = prime_count(n); break;
    case 2:
    case 3: result = matrix(n, mode == 2); break;
    case 4: result = subset_zeta(n); break;
    case 5: result = partitions(n); break;
    default: return 1;
    }
    std::cout << result << '\n';
}
