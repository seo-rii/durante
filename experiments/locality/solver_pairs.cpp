// Deterministic solver pairs. The input selects a workload and its data.
#include <algorithm>
#include <cstdint>
#include <functional>
#include <iostream>
#include <queue>
#include <string>
#include <utility>
#include <vector>

using std::uint32_t;
using std::uint64_t;

struct Generator {
    uint32_t x;

    uint32_t next() {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        return x;
    }
};

static uint64_t merge_cost(uint32_t n, Generator &rng) {
    std::vector<uint64_t> lengths(n);
    for (auto &length : lengths)
        length = 1 + rng.next() % 1'000'000;
    if (n % 2 == 0)
        lengths.push_back(0);
    std::priority_queue<uint64_t, std::vector<uint64_t>, std::greater<>> heap(
        std::greater<>{}, std::move(lengths));
    uint64_t cost = 0;
    while (heap.size() > 1) {
        uint64_t sum = 0;
        for (int i = 0; i < 3; ++i) {
            sum += heap.top();
            heap.pop();
        }
        cost += sum;
        heap.push(sum);
    }
    return cost;
}

static int root(std::vector<int> &parent, int u) {
    if (parent[u] < 0)
        return u;
    return parent[u] = root(parent, parent[u]);
}

static uint64_t mst(uint32_t n, Generator &rng) {
    struct Edge {
        uint32_t u, v, weight;
    };
    std::vector<Edge> edges;
    edges.reserve(3 * n - 1);
    for (uint32_t i = 1; i < n; ++i)
        edges.push_back({i - 1, i, 1 + rng.next() % 1'000'000});
    for (uint32_t i = 0; i < 2 * n; ++i) {
        uint32_t u = rng.next() % n;
        uint32_t v = rng.next() % n;
        edges.push_back({u, v, 1 + rng.next() % 1'000'000});
    }
    std::sort(edges.begin(), edges.end(),
              [](const Edge &a, const Edge &b) { return a.weight < b.weight; });
    std::vector<int> parent(n, -1);  // Roots store negative component sizes.
    uint64_t cost = 0;
    for (const Edge &edge : edges) {
        int u = root(parent, edge.u);
        int v = root(parent, edge.v);
        if (u == v)
            continue;
        if (parent[u] > parent[v])
            std::swap(u, v);
        parent[u] += parent[v];
        parent[v] = u;
        cost += edge.weight;
    }
    return cost;
}

static uint64_t kmer(uint32_t n, Generator &rng) {
    struct Node {
        uint32_t go[4]{};
        uint32_t fail = 0;
        uint32_t matches = 0;
    };
    std::vector<Node> trie(1);
    for (int pattern = 0; pattern < 4096; ++pattern) {
        uint32_t u = 0;
        for (int j = 0; j < 10; ++j) {
            uint32_t c = rng.next() % 4;
            if (!trie[u].go[c]) {
                trie[u].go[c] = trie.size();
                trie.emplace_back();
            }
            u = trie[u].go[c];
        }
        ++trie[u].matches;
    }

    // Complete the Aho-Corasick transitions in increasing depth order.
    std::queue<uint32_t> pending;
    for (uint32_t child : trie[0].go)
        if (child)
            pending.push(child);
    while (!pending.empty()) {
        Node &u = trie[pending.front()];
        pending.pop();
        const Node &fallback = trie[u.fail];
        u.matches += fallback.matches;
        for (int c = 0; c < 4; ++c) {
            if (u.go[c]) {
                trie[u.go[c]].fail = fallback.go[c];
                pending.push(u.go[c]);
            } else {
                u.go[c] = fallback.go[c];
            }
        }
    }

    uint64_t total = 0;
    uint32_t state = 0;
    for (uint32_t i = 0; i < n; ++i) {
        state = trie[state].go[rng.next() % 4];
        total += trie[state].matches;
    }
    return total;
}

static uint64_t subsets(uint32_t k, Generator &rng) {
    const uint32_t count = 1u << k;
    std::vector<uint32_t> values(count);
    for (auto &value : values)
        value = rng.next() % 16;
    for (uint32_t half = 1; half < count; half *= 2)
        for (uint32_t base = 0; base < count; base += 2 * half)
            for (uint32_t j = 0; j < half; ++j)
                values[base + half + j] += values[base + j];

    // Each subset sum fits in 32 bits. Accumulate its square modulo 2^64.
    uint64_t sum = 0;
    for (uint64_t value : values)
        sum += value * value;
    return sum;
}

static uint64_t lis(uint32_t n, Generator &rng) {
    std::vector<uint32_t> tails;
    for (uint32_t i = 0; i < n; ++i) {
        uint32_t value = rng.next() % 65536;
        auto it = std::lower_bound(tails.begin(), tails.end(), value);
        if (it == tails.end())
            tails.push_back(value);
        else
            *it = value;
    }
    return tails.size();
}

static uint64_t inverse(uint32_t n, Generator &rng) {
    constexpr uint64_t modulus = 1'000'000'007;
    uint64_t sum = 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint64_t base = 1 + rng.next() % (modulus - 1);
        uint64_t result = 1;
        for (uint64_t exponent = modulus - 2; exponent; exponent >>= 1) {
            if (exponent & 1)
                result = result * base % modulus;
            base = base * base % modulus;
        }
        sum += result;
    }
    return sum % modulus;
}

int main() {
    std::string task;
    uint32_t n;
    Generator rng{};
    if (!(std::cin >> task >> n >> rng.x) || !n || !rng.x)
        return 1;
    uint64_t answer;
    if (task == "merge")
        answer = merge_cost(n, rng);
    else if (task == "mst")
        answer = mst(n, rng);
    else if (task == "kmer")
        answer = kmer(n, rng);
    else if (task == "subsets" && n <= 23)
        answer = subsets(n, rng);
    else if (task == "lis")
        answer = lis(n, rng);
    else if (task == "inverse")
        answer = inverse(n, rng);
    else
        return 1;
    std::cout << answer << '\n';
}
