// Count primes <= n. Slot i represents 2*i + 3, with 2 counted separately.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <vector>

using std::size_t;

static std::vector<std::uint8_t> sieve(size_t n) {
    std::vector<std::uint8_t> flags((n - 1) / 2, 1);
    for (size_t p = 3; p * p <= n; p += 2) {
        if (!flags[(p - 3) / 2]) continue;
        for (size_t i = (p * p - 3) / 2; i < flags.size(); i += p)
            flags[i] = 0;
    }
    return flags;
}

static unsigned count(size_t n) {
    if (n < 2) return 0;
#ifdef SEGMENT
    struct Factor {
        size_t p, next;
    };
    size_t root = 1;
    while ((root + 1) * (root + 1) <= n) ++root;
    const auto small = sieve(root);
    std::vector<Factor> factors;
    for (size_t i = 0; i < small.size(); ++i) {
        if (small[i]) {
            const size_t p = 2 * i + 3;
            factors.push_back({p, (p * p - 3) / 2});
        }
    }

    constexpr size_t width = 32768;
    const size_t slots = (n - 1) / 2;
    std::vector<std::uint8_t> flags(width);
    unsigned total = 1;
    for (size_t start = 0; start < slots; start += width) {
        const size_t end = std::min(slots, start + width);
        const auto last = flags.begin() + (end - start);
        std::fill(flags.begin(), last, 1);
        for (auto& f : factors) {
            // Carry the first unprocessed odd multiple across segment boundaries.
            size_t i = f.next;
            for (; i < end; i += f.p)
                flags[i - start] = 0;
            f.next = i;
        }
        total = std::accumulate(flags.begin(), last, total);
    }
    return total;
#else
    const auto flags = sieve(n);
    return std::accumulate(flags.begin(), flags.end(), 1u);
#endif
}

int main() {
    int n;
    if (!(std::cin >> n) || n < 0 || n > 80000000) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    std::cout << count(n) << '\n';
}
