// Sum shortest-path costs from vertex zero on a weighted ring with jumps.
#include <array>
#include <charconv>
#include <cstdint>
#include <functional>
#include <iostream>
#include <queue>
#include <string>
#include <utility>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, span, state;
    if (!number(n) || !number(span) || !number(state) ||
        n < 3 || n > 65536 || span < 1 || span > n - 2) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto draw = [&](uint32_t width) {
        state = state * 1664525u + 1013904223u;
        return static_cast<uint32_t>((uint64_t(state) * width) >> 32);
    };
    constexpr uint32_t max_toll = 32;
    using Arc = std::pair<uint32_t, uint32_t>;
    std::vector<std::array<Arc, 4>> roads(n);
    for (uint32_t u = 0; u < n; ++u) {
        roads[u][0] = {(u + 1) % n, draw(max_toll) + 1};
        for (unsigned i = 1; i < 4; ++i) {
            const uint32_t v = (u + 2 + draw(span)) % n;
            roads[u][i] = {v, draw(max_toll) + 1};
        }
    }

#ifdef DIAL
    // Pending costs span at most max_toll+1 consecutive values, even after wrap.
    std::array<std::vector<uint32_t>, max_toll + 1> buckets;
    uint32_t cursor = 0;
    auto push = [&](uint32_t cost, uint32_t v) { buckets[cost % buckets.size()].push_back(v); };
#else
    using Entry = std::pair<uint32_t, uint32_t>;
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> heap;
    auto push = [&](uint32_t cost, uint32_t v) { heap.emplace(cost, v); };
#endif
    std::vector<uint32_t> distance(n, n * max_toll);
    distance[0] = 0;
    push(0, 0);
    uint64_t total = 0;
    // Successor arcs guarantee all n vertices can be settled.
    for (uint32_t left = n; left > 0;) {
#ifdef DIAL
        while (buckets[cursor % buckets.size()].empty()) ++cursor;
        auto& bucket = buckets[cursor % buckets.size()];
        const uint32_t cost = cursor, u = bucket.back();
        bucket.pop_back();
#else
        const auto [cost, u] = heap.top();
        heap.pop();
#endif
        if (distance[u] != cost) continue;
        --left;
        total += cost;
        for (const auto& [v, toll] : roads[u]) {
            if (cost + toll < distance[v]) {
                distance[v] = cost + toll;
                push(distance[v], v);
            }
        }
    }
    std::cout << total << '\n';
}
