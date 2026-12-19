// Find the largest sum of any k-by-k square of decimal digits.
#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int h, w, k;
    if (!(std::cin >> h >> w >> k) || h < 1 || h > 4096 || w < 1 || w > 4096 ||
        h * w > (1 << 20) || k < 1 || k > 64 || k > h || k > w) return 1;

    int best = 0;
#ifdef ROLLING
    std::vector<unsigned char> ring(k * w);
    std::vector<int> columns(w);
#else
    const int stride = w + 1;
    std::vector<int> prefix((h + 1) * stride);
#endif
    std::string row;
    for (int i = 0; i < h; ++i) {
        if (!(std::cin >> row) || static_cast<int>(row.size()) != w) return 1;
        for (char digit : row) if (digit < '0' || digit > '9') return 1;
#ifdef ROLLING
        auto* expired = ring.data() + (i % k) * w;
        for (int j = 0; j < w; ++j) {
            const int value = row[j] - '0';
            columns[j] += value - expired[j];
            expired[j] = static_cast<unsigned char>(value);
        }
        if (i + 1 < k) continue;
        int sum = 0;
        for (int j = 0; j < k; ++j) sum += columns[j];
        best = std::max(best, sum);
        for (int j = k; j < w; ++j) {
            sum += columns[j] - columns[j - k];
            best = std::max(best, sum);
        }
#else
        const auto* above = prefix.data() + i * stride;
        auto* current = prefix.data() + (i + 1) * stride;
        int sum = 0;
        for (int j = 0; j < w; ++j) {
            sum += row[j] - '0';
            current[j + 1] = above[j + 1] + sum;
        }
#endif
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
#ifndef ROLLING
    for (int i = k; i <= h; ++i) {
        const auto* bottom = prefix.data() + i * stride;
        const auto* top = prefix.data() + (i - k) * stride;
        for (int j = k; j <= w; ++j) {
            const int sum = bottom[j] - top[j] - bottom[j - k] + top[j - k];
            best = std::max(best, sum);
        }
    }
#endif
    std::cout << best << '\n';
}
