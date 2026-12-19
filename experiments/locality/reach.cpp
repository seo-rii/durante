// Count distinct positive subset sums at most the given limit.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, limit;
    if (!(std::cin >> n >> limit) || n < 0 || n > 448 || limit < 0 || limit > 65599) return 1;
    std::vector<int> weights(n);
    for (int &weight : weights) {
        if (!(std::cin >> weight) || weight < 0 || weight > 65599) return 1;
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    int total = 0;
#ifdef WORD
    const int last = limit / 64;
    std::vector<std::uint64_t> bits(last + 1);
    bits[0] = 1;
    for (int w : weights) {
        if (w > limit) continue;
        const int q = w / 64, r = w % 64;
        if (r == 0) {
            for (int i = last; i >= q; --i) bits[i] |= bits[i - q];
        } else {
            for (int i = last; i > q; --i)
                bits[i] |= (bits[i - q] << r) | (bits[i - q - 1] >> (64 - r));
            bits[q] |= bits[0] << r;
        }
    }
    // All shifts are to the left. Excess bits can only move farther out.
    bits.back() &= UINT64_MAX >> (63 - limit % 64);
    for (auto word : bits) total += std::popcount(word);
#else
    std::vector<std::uint8_t> state(limit + 1);
    state[0] = 1;
    for (int w : weights) {
        for (int i = limit; i >= w; --i) state[i] |= state[i - w];
    }
    for (auto value : state) total += value;
#endif
    std::cout << total - 1 << '\n';
}
