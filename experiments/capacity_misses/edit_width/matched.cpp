#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

#if CELL_BITS == 32
using Cell = std::uint32_t;
#elif CELL_BITS == 16
using Cell = std::uint16_t;
#else
#error unsupported cell width
#endif
#if ARITH_BITS == 32
using Arithmetic = std::uint32_t;
#elif ARITH_BITS == 64
using Arithmetic = std::uint64_t;
#else
#error unsupported arithmetic width
#endif

template <typename Slot, typename Calc>
std::size_t distance(const std::string& a, const std::string& b) {
    const std::size_t width = b.size() + 1;
    std::vector<Slot> table((a.size() + 1) * width);
    for (std::size_t j = 0; j < width; ++j) table[j] = static_cast<Slot>(j);
    for (std::size_t i = 1; i <= a.size(); ++i) {
        Slot* current = table.data() + i * width;
        const Slot* previous = current - width;
        current[0] = static_cast<Slot>(i);
        Calc left = static_cast<Calc>(i);
        for (std::size_t j = 1; j < width; ++j) {
            if constexpr (!CARRY_LEFT) left = current[j - 1];
            const Calc best = std::min({left + Calc{1}, Calc(previous[j]) + Calc{1},
                                        Calc(previous[j - 1]) + Calc(a[i - 1] != b[j - 1])});
            current[j] = static_cast<Slot>(best);
            if constexpr (CARRY_LEFT) left = best;
        }
    }
    return table.back();
}

int main() {
    std::string a, b;
    if (!std::getline(std::cin, a) || !std::getline(std::cin, b)) return 1;
    const auto width = b.size() + 1;
    if (a.size() + 1 > std::numeric_limits<std::size_t>::max() / width) return 1;
    const auto longest = std::max(a.size(), b.size());
    const bool fits = longest <= std::numeric_limits<Cell>::max() &&
                      longest < std::numeric_limits<Arithmetic>::max();
    std::cout << (fits ? distance<Cell, Arithmetic>(a, b) : distance<std::size_t, std::size_t>(a, b)) << '\n';
}
