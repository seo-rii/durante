// Minimum cost and heaviest link in a spanning tree of a weighted ring with chords.
#include <algorithm>
#include <bit>
#include <charconv>
#include <cstdint>
#include <functional>
#include <iostream>
#include <numeric>
#include <queue>
#include <string>
#include <utility>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, k, seed;
    if (!read_number(n) || !read_number(k) || !read_number(seed) ||
        !std::has_single_bit(n) || n > 32768 || k == 0 || k > 24 || k > n / 4) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef PRIM
    using Arc = std::pair<uint32_t, uint32_t>;
    std::vector<std::vector<Arc>> graph(n);
    for (auto& row : graph) row.reserve(2 * k);
#else
    struct Edge { uint32_t weight, u, v; };
    std::vector<Edge> edges;
    edges.reserve(n * k);
#endif
    for (uint32_t u = 0; u < n; ++u) {
        for (uint32_t j = 0; j < k; ++j) {
            const uint32_t step = 1 + ((0x9e3779b9u * j) & (n / 4 - 1));
            const uint32_t v = (u + step) & (n - 1);
            uint32_t w = (seed ^ (32 * u + j)) * 0x7feb352du;
            w = (w ^ (w >> 16)) * 0x846ca68bu;
            w ^= w >> 15;
#ifdef PRIM
            graph[u].emplace_back(w, v);
            graph[v].emplace_back(w, u);
#else
            edges.push_back({w, u, v});
#endif
        }
    }

    uint64_t total = 0;
    uint32_t peak = 0;
#ifdef PRIM
    std::priority_queue<Arc, std::vector<Arc>, std::greater<Arc>> queue;
    std::vector<uint64_t> best(n, UINT64_MAX);
    std::vector<unsigned char> seen(n);
    uint32_t remaining = n;
    queue.emplace(0, 0);
    while (!queue.empty()) {
        auto [weight, u] = queue.top();
        queue.pop();
        if (seen[u]) continue;
        seen[u] = 1;
        total += weight;
        peak = std::max(peak, weight);
        if (--remaining == 0) break;
        for (auto [w, v] : graph[u]) {
            if (!seen[v] && w < best[v]) {
                best[v] = w;
                queue.emplace(w, v);
            }
        }
    }
#else
    std::sort(edges.begin(), edges.end(), [](const Edge& a, const Edge& b) { return a.weight < b.weight; });
    std::vector<uint32_t> parent(n), size(n, 1);
    std::iota(parent.begin(), parent.end(), 0u);
    auto root = [&](uint32_t u) {
        while (u != parent[u]) {
            parent[u] = parent[parent[u]];
            u = parent[u];
        }
        return u;
    };
    for (auto [w, u, v] : edges) {
        auto a = root(u), b = root(v);
        if (a == b) continue;
        if (size[a] < size[b]) std::swap(a, b);
        parent[b] = a;
        size[a] += size[b];
        total += w;
        peak = w;
        if (size[a] == n) break;
    }
#endif
    std::cout << total << ' ' << peak << '\n';
}
