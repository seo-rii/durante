// Count ordered pairs, including each vertex with itself, in the same strong component.
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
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

struct Frame {
    uint32_t vertex, next;
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, width, state;
    if (!number(n) || !number(width) || !number(state) ||
        n < 1 || n > 65536 || width < 1 || width > n || n % width != 0) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<std::array<uint32_t, 3>> edges(n);
    for (uint32_t u = 0; u < n; ++u) {
        for (auto& v : edges[u]) {
            state = state * 1664525u + 1013904223u;
            v = u - u % width + ((uint64_t(state) * width) >> 32);
        }
    }

    uint64_t total = 0;
    std::vector<Frame> dfs;
#ifdef TARJAN
    uint32_t clock = 0;
    std::vector<uint32_t> index(n), low(n), pending;
    auto enter = [&](uint32_t u) {
        index[u] = low[u] = ++clock;
        pending.push_back(u);
        dfs.push_back({u, 0});
    };
    for (uint32_t start = 0; start < n; ++start) {
        if (index[start]) continue;
        enter(start);
        while (!dfs.empty()) {
            const uint32_t u = dfs.back().vertex;
            if (dfs.back().next < edges[u].size()) {
                const uint32_t v = edges[u][dfs.back().next++];
                if (!index[v]) enter(v);
                else low[u] = std::min(low[u], index[v]);
                continue;
            }
            dfs.pop_back();
            if (!dfs.empty()) {
                const uint32_t parent = dfs.back().vertex;
                low[parent] = std::min(low[parent], low[u]);
            }
            if (low[u] != index[u]) continue;
            uint64_t size = 0;
            for (;;) {
                const uint32_t v = pending.back();
                pending.pop_back();
                index[v] = n + 1;  // Completed vertices can no longer lower a lowlink.
                ++size;
                if (v == u) break;
            }
            total += size * size;
        }
    }
#else
    std::vector<std::vector<uint32_t>> reverse(n);
    for (uint32_t u = 0; u < n; ++u)
        for (uint32_t v : edges[u]) reverse[v].push_back(u);

    std::vector<char> seen(n);
    std::vector<uint32_t> order;
    for (uint32_t start = 0; start < n; ++start) {
        if (seen[start]) continue;
        seen[start] = true;
        dfs.push_back({start, 0});
        while (!dfs.empty()) {
            const uint32_t u = dfs.back().vertex;
            if (dfs.back().next == edges[u].size()) {
                order.push_back(u);
                dfs.pop_back();
                continue;
            }
            const uint32_t v = edges[u][dfs.back().next++];
            if (seen[v]) continue;
            seen[v] = true;
            dfs.push_back({v, 0});
        }
    }
    // Traverse the transpose in descending order of finishing time.
    std::vector<uint32_t> stack;
    while (!order.empty()) {
        const uint32_t start = order.back();
        order.pop_back();
        if (!seen[start]) continue;
        seen[start] = false;
        stack.push_back(start);
        uint64_t size = 0;
        while (!stack.empty()) {
            const uint32_t u = stack.back();
            stack.pop_back();
            ++size;
            for (uint32_t v : reverse[u]) {
                if (!seen[v]) continue;
                seen[v] = false;
                stack.push_back(v);
            }
        }
        total += size * size;
    }
#endif
    std::cout << total << '\n';
}
