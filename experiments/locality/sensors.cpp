// Sum the largest smoothed sensor level in each frame, in units of 2^-window.
#include <algorithm>
#include <cstdint>
#include <iostream>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, channels, window;
    std::int64_t seed;
    if (!(std::cin >> n >> channels >> window >> seed) ||
        n < 1 || n > 3145728 || channels < 1 || channels > 32 ||
        window < 1 || window > 32 || n % (channels * window) != 0 ||
        seed < 0 || seed > UINT32_MAX)
        return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    double readings[32 * 32], levels[32];
    const int frame_size = channels * window;
    const auto scale = std::uint64_t{1} << window;
    std::uint64_t answer = 0;
    for (int first = 0; first < n; first += frame_size) {
        for (int i = 0; i < frame_size; ++i) {
            const std::uint32_t code = std::uint32_t(seed) + 2654435769u * (first + i);
            readings[i] = code >> 20;
        }
#ifdef BATCHED
        std::fill_n(levels, channels, 0.0);
        for (int t = 0; t < window; ++t) {
            for (int c = 0; c < channels; ++c)
                levels[c] = (levels[c] + readings[t * channels + c]) * 0.5;
        }
#else
        for (int c = 0; c < channels; ++c) {
            double level = 0;
            for (int t = 0; t < window; ++t)
                level = (level + readings[t * channels + c]) * 0.5;
            levels[c] = level;
        }
#endif
        // Each scaled final level is an exact integer below 2^44.
        const double peak = *std::max_element(levels, levels + channels);
        answer += static_cast<std::uint64_t>(peak * scale);
    }
    std::cout << answer << '\n';
}
