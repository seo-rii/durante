// Each day, build the largest square of unit tiles and add its side length.
#include <cmath>
#include <cstdint>
#include <iostream>

constexpr std::uint32_t modulus = 1u << 29;

static std::uint32_t side(std::uint32_t tiles) {
    const double area = tiles;
#ifdef NEWTON
    double x = 32768;
    for (int step = 0; step < 4; ++step)
        x = 0.5 * (x + area / x);
#else
    const double x = std::sqrt(area);
#endif
    // Both estimates are less than one unit from the exact root.
    auto k = static_cast<std::uint32_t>(x);
    k -= k * k > tiles;
    k += (k + 1) * (k + 1) <= tiles;
    return k;
}

template<bool reuse>
static std::uint64_t solve(int days, std::uint32_t state, std::uint64_t multiplier) {
    std::uint32_t spare = 0;
    std::uint64_t total = 0;
    for (int day = 0; day < days; ++day) {
        const std::uint32_t tiles = (1u << 28) + state + spare;
        const std::uint32_t k = side(tiles);
        total += k;
        if constexpr (reuse)
            spare = tiles - k * k;
        state = (state * multiplier + 1) % modulus;
    }
    return total;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int days, seed, multiplier, reuse;
    if (!(std::cin >> days >> seed >> multiplier >> reuse) ||
        days < 1 || days > 500000 || seed < 0 || seed >= int(modulus) ||
        multiplier < 0 || multiplier >= int(modulus) || (reuse != 0 && reuse != 1))
        return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    const auto total = reuse ? solve<true>(days, seed, multiplier)
                             : solve<false>(days, seed, multiplier);
    std::cout << total << '\n';
}
