// Transpose the same matrix with or without one padding word per source row.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool read_number(uint32_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t rows, cols, pad, state;
    if (!read_number(rows) || !read_number(cols) || !read_number(pad) || !read_number(state) ||
        rows < 1 || rows > 2048 || cols < 1 || cols > 2048 || pad > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const auto stride = cols + pad;
    std::vector<uint32_t> src(rows * stride), dst(cols * rows);
    for (uint32_t i = 0; i < rows; ++i) {
        for (uint32_t j = 0; j < cols; ++j) {
            state += 2654435761u;
            src[i * stride + j] = state;
        }
    }

    auto copy = [&](uint32_t i0, uint32_t i1, uint32_t j0, uint32_t j1) {
        for (uint32_t j = j0; j < j1; ++j) {
            for (uint32_t i = i0; i < i1; ++i) {
                dst[j * rows + i] = src[i * stride + j];
            }
        }
    };
#ifdef BLOCKED
    constexpr uint32_t tile = 32;
    for (uint32_t j = 0; j < cols; j += tile) {
        for (uint32_t i = 0; i < rows; i += tile) {
            copy(i, std::min(i + tile, rows), j, std::min(j + tile, cols));
        }
    }
#else
    copy(0, rows, 0, cols);
#endif

    uint64_t total = 0;
    for (uint32_t k = 0; k < dst.size(); ++k) total += uint64_t(k + 1) * dst[k];
    std::cout << total << '\n';
}
