// Minimum number of single-character insertions and deletions.
#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

static int distance(const std::string& a, const std::string& b) {
    const int n = a.size(), m = b.size();
#ifdef MYERS
    const int offset = n + m + 1;
    std::vector<int> far(2 * offset + 1);
    for (int d = 0; d <= n + m; ++d) {
        // The previous layer uses the opposite parity of diagonals.
        for (int k = -d; k <= d; k += 2) {
            const int i = offset + k;
            int x = (k == -d || (k != d && far[i - 1] < far[i + 1]))
                        ? far[i + 1] : far[i - 1] + 1;
            int y = x - k;
            while (x < n && y < m && a[x] == b[y]) {
                ++x;
                ++y;
            }
            far[i] = x;
            if (x >= n && y >= m) return d;
        }
    }
    std::abort();
#else
    std::vector<int> row(m + 1);
    std::iota(row.begin(), row.end(), 0);
    for (int i = 0; i < n; ++i) {
        int diagonal = row[0];
        row[0] = i + 1;
        for (int j = 0; j < m; ++j) {
            const int up = row[j + 1];
            row[j + 1] = a[i] == b[j] ? diagonal : 1 + std::min(row[j], up);
            diagonal = up;
        }
    }
    return row.back();
#endif
}

static bool valid(const std::string& word) {
    return word.size() <= 6000 && std::all_of(word.begin(), word.end(),
        [](char c) { return 'A' <= c && c <= 'Z'; });
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string a, b;
    if (!(std::cin >> a >> b) || !valid(a) || !valid(b)) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    std::cout << distance(a, b) << '\n';
}
