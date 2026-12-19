// Sum all complete vertical windows in a generated grayscale image.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string s;
    if (!(std::cin >> s)) return false;
    const char* end = s.data() + s.size();
    auto [p, error] = std::from_chars(s.data(), end, value);
    return error == std::errc{} && p == end;
}

static uint32_t factor(uint32_t seed, uint32_t index) {
    const uint32_t z = (seed ^ index) * 0x9e3779b9u;
    return 1 + (z >> 24);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t h, w, k, pad, seed;
    if (!number(h) || !number(w) || !number(k) || !number(pad) || !number(seed) ||
        !w || w > 1024 || h > 4096 || !k || k > h || pad > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t stride = w + pad;
    std::vector<uint32_t> across(w), image(h * stride);
    for (uint32_t x = 0; x < w; ++x) across[x] = factor(seed, 2 * x + 1);
    for (uint32_t y = 0; y < h; ++y) {
        const uint32_t scale = factor(seed, 2 * y);
        for (uint32_t x = 0; x < w; ++x)
            image[y * stride + x] = scale * across[x];
    }

    uint64_t total = 0, weighted = 0;
#ifdef ROW
    std::vector<uint32_t> sums(w);
    for (uint32_t y = 0; y < k - 1; ++y) {
        for (uint32_t x = 0; x < w; ++x)
            sums[x] += image[y * stride + x];
    }
    for (uint32_t t = 0; t <= h - k; ++t) {
        for (uint32_t x = 0; x < w; ++x) {
            uint32_t sum = sums[x] + image[(t + k - 1) * stride + x];
            total += sum;
            weighted += uint64_t(sum) * (t * w + x + 1);
            sums[x] = sum - image[t * stride + x];
        }
    }
#else
    for (uint32_t x = 0; x < w; ++x) {
        uint32_t sum = 0;
        for (uint32_t y = 0; y < k - 1; ++y) sum += image[y * stride + x];
        for (uint32_t t = 0; t <= h - k; ++t) {
            sum += image[(t + k - 1) * stride + x];
            total += sum;
            weighted += uint64_t(sum) * (t * w + x + 1);
            sum -= image[t * stride + x];
        }
    }
#endif
    std::cout << total << ' ' << weighted << '\n';
}
