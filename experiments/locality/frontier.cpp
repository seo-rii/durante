// Sum the distances from each depot to all vertices in a directed toll graph.
#include <bit>
#include <cstdint>
#include <deque>
#include <functional>
#include <iostream>
#include <queue>
#include <vector>

using std::uint32_t;
using std::uint64_t;

struct Entry {
    uint32_t cost, vertex;

    // Keep equal-cost choices independent of node numbering.
    bool operator>(const Entry& other) const { return cost > other.cost; }
};

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[3];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t n = header[0], degree = header[1], q = header[2];
    if (!n || n > 196608 || !degree || degree > 10 || !q || q > 3) return 1;
    std::vector<uint32_t> sources(q), edges(n * degree);
    for (auto* words : {&sources, &edges}) {
        if (!std::cin.read(reinterpret_cast<char*>(words->data()), words->size() * sizeof(uint32_t))) return 1;
    }
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    for (uint32_t edge : edges) if ((edge >> 1) >= n) return 1;

    uint64_t total = 0;
    for (uint32_t source : sources) {
        if (source >= n) return 1;
        std::vector<uint32_t> dist(n, n);
        dist[source] = 0;
#ifdef HEAP
        std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> queue;
        queue.push({0, source});
#else
        std::deque<Entry> queue;
        queue.push_back({0, source});
#endif
        while (!queue.empty()) {
#ifdef HEAP
            const auto [cost, u] = queue.top();
            queue.pop();
#else
            const auto [cost, u] = queue.front();
            queue.pop_front();
#endif
            if (cost != dist[u]) continue;
            for (uint32_t i = u * degree; i < (u + 1) * degree; ++i) {
                const uint32_t v = edges[i] >> 1, toll = edges[i] & 1;
                if (cost + toll >= dist[v]) continue;
                dist[v] = cost + toll;
#ifdef HEAP
                queue.push({dist[v], v});
#else
                if (toll) queue.push_back({dist[v], v});
                else queue.push_front({dist[v], v});
#endif
            }
        }
        for (uint32_t d : dist) {
            if (d == n) return 1;
            total += d;
        }
    }
    std::cout << total << '\n';
}
