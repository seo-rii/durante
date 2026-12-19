// CPU-intensive paired solvers. Each instance is supplied in full on stdin.
#include <algorithm>
#include <cstdint>
#include <functional>
#include <iostream>
#include <queue>
#include <string>
#include <utility>
#include <vector>

#if !defined(METHOD) || (METHOD != 0 && METHOD != 1)
#error "Define METHOD as 0 or 1"
#endif

using std::cin;
using std::uint32_t;
using std::uint64_t;
using std::vector;

struct Digest {
    uint64_t value = 14695981039346656037ULL;

    void emit(uint32_t word) {
        value = (value ^ word) * 1099511628211ULL;
    }
};

int pack(int n) {
    int capacity;
    cin >> capacity;
    vector<std::pair<int, int>> items(n);
    for (auto &[weight, value] : items)
        cin >> weight >> value;
#if METHOD == 0
    // Best value with weight at most j.
    vector<int> best(capacity + 1);
    for (auto [weight, value] : items)
        for (int j = capacity; j >= weight; --j)
            best[j] = std::max(best[j], best[j - weight] + value);
    return best[capacity];
#else
    // Minimum weight for value exactly j. Unreachable states exceed capacity.
    int total = 0;
    for (auto item : items)
        total += item.second;
    vector<int> cost(total + 1, capacity + 1);
    cost[0] = 0;
    int limit = 0;
    for (auto [weight, value] : items) {
        limit += value;
        for (int j = limit; j >= value; --j)
            cost[j] = std::min(cost[j], cost[j - value] + weight);
    }
    while (cost[total] > capacity)
        --total;
    return total;
#endif
}

uint64_t radius(int n) {
    struct Point { int x, y; };
    int r;
    cin >> r;
    vector<Point> points(n);
    for (auto &p : points)
        cin >> p.x >> p.y;
#if METHOD == 1
    std::sort(points.begin(), points.end(), [](Point a, Point b) { return a.x < b.x; });
#endif
    uint64_t total = 0;
    for (int i = 0; i < n; ++i) {
        for (int j = i + 1; j < n; ++j) {
            std::int64_t dx = points[j].x - points[i].x;
#if METHOD == 1
            if (dx > r)
                break;
#endif
            std::int64_t dy = points[j].y - points[i].y;
            total += dx * dx + dy * dy <= std::int64_t(r) * r;
        }
    }
    return total;
}

uint64_t routes(int n) {
    // A positive-weight simple path costs at most 9*(n-1).
    const int inf = 10 * n;
    Digest hash;
#if METHOD == 0
    vector<vector<int>> dist(n, vector<int>(n, inf));
    for (int i = 0; i < n; ++i) {
        std::string row;
        cin >> row;
        for (int j = 0; j < n; ++j)
            if (row[j] != '0')
                dist[i][j] = row[j] - '0';
        dist[i][i] = 0;
    }
    for (int k = 0; k < n; ++k) {
        for (auto &row : dist) {
            int prefix = row[k];
            if (prefix == inf)
                continue;
            for (int j = 0; j < n; ++j)
                row[j] = std::min(row[j], prefix + dist[k][j]);
        }
    }
    for (const auto &row : dist)
        for (int distance : row)
            hash.emit(distance);
#else
    vector<vector<std::pair<int, int>>> edges(n);
    for (int i = 0; i < n; ++i) {
        std::string row;
        cin >> row;
        for (int j = 0; j < n; ++j)
            if (row[j] != '0')
                edges[i].emplace_back(j, row[j] - '0');
    }
    using Entry = std::pair<int, int>;
    for (int start = 0; start < n; ++start) {
        vector<int> dist(n, inf);
        std::priority_queue<Entry, vector<Entry>, std::greater<>> heap;
        dist[start] = 0;
        heap.emplace(0, start);
        while (!heap.empty()) {
            auto [cost, u] = heap.top();
            heap.pop();
            if (cost != dist[u])
                continue;
            for (auto [v, weight] : edges[u]) {
                if (cost + weight < dist[v]) {
                    dist[v] = cost + weight;
                    heap.emplace(dist[v], v);
                }
            }
        }
        for (int distance : dist)
            hash.emit(distance);
    }
#endif
    return hash.value;
}

// All coefficient operations wrap in the ring of integers modulo 2^32.
// Write 2*n words including one trailing zero for the recursive products.
void schoolbook(const uint32_t *a, const uint32_t *b, uint32_t *out, int n) {
    std::fill(out, out + 2 * n, 0);
    for (int i = 0; i < n; ++i) {
        if (a[i] == 0)
            continue;
        for (int j = 0; j < n; ++j)
            out[i + j] += a[i] * b[j];
    }
}

#if METHOD == 1
void karatsuba(const uint32_t *a, const uint32_t *b, uint32_t *out, int n, uint32_t *tmp) {
    if (n <= 192 || n % 2 != 0) {
        schoolbook(a, b, out, n);
        return;
    }
    int half = n / 2;
    karatsuba(a, b, out, half, tmp);
    karatsuba(a + half, b + half, out + n, half, tmp);
    // The two half-size sums and their product use 2*n words here.
    // A further 2*n words suffice for the recursive call's scratch space.
    for (int i = 0; i < half; ++i) {
        tmp[i] = a[i] + a[i + half];
        tmp[i + half] = b[i] + b[i + half];
    }
    uint32_t *cross = tmp + n;
    karatsuba(tmp, tmp + half, cross, half, tmp + 2 * n);
    for (int i = 0; i < n; ++i)
        cross[i] -= out[i] + out[i + n];
    for (int i = 0; i < n; ++i)
        out[i + half] += cross[i];
}
#endif

uint64_t poly(int n) {
    vector<uint32_t> a(n), b(n), out(2 * n);
    for (auto &x : a)
        cin >> x;
    for (auto &x : b)
        cin >> x;
#if METHOD == 0
    schoolbook(a.data(), b.data(), out.data(), n);
#else
    vector<uint32_t> tmp(4 * n);
    karatsuba(a.data(), b.data(), out.data(), n, tmp.data());
#endif
    Digest hash;
    for (int i = 0; i < 2 * n - 1; ++i)
        hash.emit(out[i]);
    return hash.value;
}

int main() {
    std::ios::sync_with_stdio(false);
    cin.tie(nullptr);
    std::string task;
    int n;
    if (!(cin >> task >> n) || n <= 0)
        return 1;
    uint64_t result;
    if (task == "pack")
        result = pack(n);
    else if (task == "radius")
        result = radius(n);
    else if (task == "routes")
        result = routes(n);
    else if (task == "poly")
        result = poly(n);
    else
        return 1;
    std::cout << result << '\n';
}
