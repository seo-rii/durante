// Find the best empty rectangle with its bottom on each successive row.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <utility>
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

static uint32_t mix(uint32_t x) {
    x = (x ^ (x >> 16)) * 0x7feb352du;
    x = (x ^ (x >> 15)) * 0x846ca68bu;
    return x ^ (x >> 16);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t h, w, mode, seed;
    if (!number(h) || !number(w) || !number(mode) || !number(seed) ||
        !h || h > 2048 || !w || w > 1024 || w % 2 || mode > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<unsigned char> empty(w);
    std::vector<uint32_t> height(w);
#ifdef BOUNDS
    std::vector<uint32_t> left(w), right(w, w);
#else
    std::vector<std::pair<uint32_t, uint32_t>> stack;
    stack.reserve(w);
#endif
    uint32_t best = 0;
    uint64_t weighted = 0;
    for (uint32_t y = 0; y < h; ++y) {
        const uint32_t tiles = y & 8 ? 0xff00ff00u : 0x00ff00ffu;
        for (uint32_t start = 0; start < w / 2; start += 32) {
            uint32_t bits = mode ? mix(seed + 16 * y + start / 32) : tiles;
            for (uint32_t x = start; x < std::min(start + 32, w / 2); ++x) {
                empty[x] = bits & 1;
                empty[x + w / 2] = empty[x] ^ 1;
                bits >>= 1;
            }
        }

        uint32_t area = 0;
#ifdef BOUNDS
        uint32_t lo = 0, hi = w;
        for (uint32_t x = 0; x < w; ++x) {
            if (empty[x]) {
                ++height[x];
                left[x] = std::max(left[x], lo);
            } else {
                height[x] = left[x] = 0;
                lo = x + 1;
            }
        }
        for (uint32_t x = w; x > 0;) {
            --x;
            if (empty[x]) {
                right[x] = std::min(right[x], hi);
                area = std::max(area, height[x] * (right[x] - left[x]));
            } else {
                right[x] = w;
                hi = x;
            }
        }
#else
        for (uint32_t x = 0; x < w; ++x)
            height[x] = empty[x] ? height[x] + 1 : 0;
        // The zero after the final column empties the stack.
        for (uint32_t x = 0; x <= w; ++x) {
            const uint32_t bar = x < w ? height[x] : 0;
            uint32_t first = x;
            while (!stack.empty() && stack.back().second > bar) {
                first = stack.back().first;
                area = std::max(area, (x - first) * stack.back().second);
                stack.pop_back();
            }
            if (bar && (stack.empty() || stack.back().second < bar))
                stack.emplace_back(first, bar);
        }
#endif
        best = std::max(best, area);
        weighted += uint64_t(y + 1) * area;
    }
    std::cout << best << ' ' << weighted << '\n';
}
