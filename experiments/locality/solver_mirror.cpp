// C++ implementation of the six algorithms in solver_pairs.rs.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <functional>
#include <iostream>
#include <queue>
#include <string>
#include <utility>
#include <vector>

using std::size_t;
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

static uint64_t merge_cost(size_t n, Generator &rng) {
    std::vector<uint64_t> lengths;
    lengths.reserve(n);
    for (size_t i = 0; i < n; ++i)
        lengths.push_back(1 + rng.next() % 1'000'000);
    if (n % 2 == 0)
        lengths.push_back(0);
    std::sort(lengths.begin(), lengths.end());
    std::deque<uint64_t> leaves(lengths.begin(), lengths.end()), sums;
    uint64_t cost = 0;
    // Each new sum is at least as large as the previous one.
    while (leaves.size() + sums.size() > 1) {
        uint64_t length = 0;
        for (int i = 0; i < 3; ++i) {
            auto &queue = sums.empty() || (!leaves.empty() && leaves.front() <= sums.front())
                              ? leaves
                              : sums;
            length += queue.front();
            queue.pop_front();
        }
        sums.push_back(length);
        cost += length;
    }
    return cost;
}

static uint64_t mst(size_t n, Generator &rng) {
    std::vector<std::vector<std::pair<size_t, uint32_t>>> graph(n);
    auto edge = [&](size_t u, size_t v, uint32_t weight) {
        graph[u].emplace_back(v, weight);
        graph[v].emplace_back(u, weight);
    };
    for (size_t i = 1; i < n; ++i)
        edge(i - 1, i, 1 + rng.next() % 1'000'000);
    for (size_t i = 0; i < 2 * n; ++i) {
        size_t u = rng.next() % n;
        size_t v = rng.next() % n;
        edge(u, v, 1 + rng.next() % 1'000'000);
    }

    std::vector<uint32_t> best(n, UINT32_MAX);
    best[0] = 0;
    using Entry = std::pair<uint32_t, size_t>;
    std::priority_queue<Entry, std::vector<Entry>, std::greater<>> heap;
    heap.emplace(0, 0);
    uint64_t total = 0;
    while (!heap.empty()) {
        auto [weight, u] = heap.top();
        heap.pop();
        if (weight != best[u])
            continue;
        best[u] = 0;  // Positive weights make zero a permanent mark.
        total += weight;
        for (auto [v, w] : graph[u]) {
            if (w < best[v]) {
                best[v] = w;
                heap.emplace(w, v);
            }
        }
    }
    return total;
}

static uint64_t kmer(size_t n, Generator &rng) {
    constexpr size_t size = 1 << 20;
    std::vector<std::uint16_t> frequency(size);
    for (int i = 0; i < 4096; ++i) {
        size_t key = 0;
        for (int j = 0; j < 10; ++j)
            key = (key << 2) | (rng.next() % 4);
        ++frequency[key];
    }

    uint64_t matches = 0;
    size_t window = 0;
    for (size_t i = 0; i < n; ++i) {
        window = ((window << 2) | (rng.next() % 4)) & (size - 1);
        if (i >= 9)
            matches += frequency[window];
    }
    return matches;
}

static uint64_t subsets(size_t bits, Generator &rng) {
    const size_t count = size_t{1} << bits;
    std::vector<uint32_t> sums;
    sums.reserve(count);
    for (size_t i = 0; i < count; ++i)
        sums.push_back(rng.next() % 16);
    for (size_t shift = 0; shift < bits; ++shift) {
        const size_t bit = size_t{1} << shift;
        for (size_t mask = 0; mask < count; ++mask)
            if (mask & bit)
                sums[mask] += sums[mask ^ bit];
    }
    uint64_t total = 0;
    for (uint64_t value : sums)
        total += value * value;
    return total;
}

static uint64_t lis(size_t n, Generator &rng) {
    constexpr size_t size = 65536;
    std::vector<uint32_t> tree(size + 1);
    for (size_t j = 0; j < n; ++j) {
        size_t value = rng.next() % size;
        uint32_t length = 0;
        // The query excludes ties. Updates use one-based indices.
        for (size_t i = value; i; i &= i - 1)
            length = std::max(length, tree[i]);
        for (size_t i = value + 1; i <= size; i += i & -i)
            tree[i] = std::max(tree[i], length + 1);
    }
    return tree[size];
}

static uint64_t inverse(size_t n, Generator &rng) {
    constexpr uint64_t modulus = 1'000'000'007;
    std::vector<std::pair<uint64_t, uint64_t>> terms;
    terms.reserve(n);
    uint64_t product = 1;
    for (size_t i = 0; i < n; ++i) {
        uint64_t value = 1 + rng.next() % (modulus - 1);
        terms.emplace_back(product, value);
        product = product * value % modulus;
    }

    uint64_t inv = 1;
    for (uint64_t exponent = modulus - 2; exponent; exponent >>= 1) {
        if (exponent & 1)
            inv = inv * product % modulus;
        product = product * product % modulus;
    }

    uint64_t sum = 0;
    for (auto it = terms.rbegin(); it != terms.rend(); ++it) {
        auto [prefix, value] = *it;
        sum += prefix * inv % modulus;
        inv = inv * value % modulus;
    }
    return sum % modulus;
}

int main() {
    std::string task;
    size_t n;
    Generator rng{};
    if (!(std::cin >> task >> std::ws) || std::cin.peek() == '-' ||
        !(std::cin >> n >> std::ws) || std::cin.peek() == '-' ||
        !(std::cin >> rng.x) || !n || !rng.x || !(std::cin >> std::ws).eof())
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
