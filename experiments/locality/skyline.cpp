// Largest rectangle under consecutive unit-width bars.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int count;
    if (!(std::cin >> count) || count < 1 || count > 262144) return 1;
    const std::size_t n = count;
    std::vector<int> h(n + 2);
    for (std::size_t i = 1; i <= n; ++i) {
        if (!(std::cin >> h[i]) || h[i] < 0 || h[i] > 999999) return 1;
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::uint64_t best = 0;
#ifdef JUMP
    // Follow completed links past bars at least as tall as this one.
    std::vector<std::size_t> left(n + 2), right(n + 2);
    for (std::size_t i = 1; i <= n; ++i) {
        std::size_t j = i - 1;
        while (j > 0 && h[j] >= h[i]) j = left[j];
        left[i] = j;
    }
    for (std::size_t i = n; i > 0; --i) {
        std::size_t j = i + 1;
        while (j <= n && h[j] >= h[i]) j = right[j];
        right[i] = j;
        best = std::max(best, std::uint64_t(h[i]) * (j - left[i] - 1));
    }
#else
    // The zero at n+1 closes every remaining span. Index 0 stays on the stack.
    std::vector<std::size_t> stack;
    stack.reserve(n + 2);
    stack.push_back(0);
    for (std::size_t i = 1; i <= n + 1; ++i) {
        while (stack.back() && h[stack.back()] >= h[i]) {
            const auto height = h[stack.back()];
            stack.pop_back();
            best = std::max(best, std::uint64_t(height) * (i - stack.back() - 1));
        }
        stack.push_back(i);
    }
#endif
    std::cout << best << '\n';
}
