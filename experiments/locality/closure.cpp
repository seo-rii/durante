// Count distinct reachable pairs in a DAG given in topological order.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, m;
    if (!(std::cin >> n >> m) || n < 1 || n > 8192 || m < 0 || m > 65536) return 1;
    std::vector<std::vector<int>> edges(n);
    for (int i = 0; i < m; ++i) {
        int u, v;
        if (!(std::cin >> u >> v) || u < 0 || u >= v || v >= n) return 1;
        edges[u].push_back(v);
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    int count = 0;
#ifdef BITS
    // Every successor row is complete by the time we first consult it.
    const int words = (n + 63) / 64;
    std::vector<std::uint64_t> rows(n * words);
    for (int u = n - 1; u >= 0; --u) {
        auto* row = rows.data() + u * words;
        for (int v : edges[u]) {
            row[v / 64] |= std::uint64_t{1} << (v % 64);
            const auto* next = rows.data() + v * words;
            for (int k = 0; k < words; ++k) row[k] |= next[k];
        }
        for (int k = 0; k < words; ++k) count += std::popcount(row[k]);
    }
#else
    // Mark on discovery. The source number replaces a full clear between searches.
    std::vector<int> stack, seen(n, -1);
    for (int start = 0; start < n; ++start) {
        stack.push_back(start);
        while (!stack.empty()) {
            int u = stack.back();
            stack.pop_back();
            for (int v : edges[u]) {
                if (seen[v] == start) continue;
                seen[v] = start;
                ++count;
                stack.push_back(v);
            }
        }
    }
#endif
    std::cout << count << '\n';
}
