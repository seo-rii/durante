// Build once per METHOD. Both binaries consume the same textual problem instance.
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <iterator>
#include <set>
#include <string>
#include <utility>
#include <vector>

#if !defined(METHOD) || (METHOD != 0 && METHOD != 1)
#error "Define METHOD as 0 or 1"
#endif

using std::cin;
using std::vector;

struct Answers {
    std::uint64_t hash = 14695981039346656037ULL;

    void emit(int value) {
        hash = (hash ^ value) * 1099511628211ULL;
    }
};

struct Fenwick {
    vector<int> tree;

    explicit Fenwick(int n) : tree(n + 1) {}

    void add(int index, int delta) {
        for (int i = index + 1; i < int(tree.size()); i += i & -i)
            tree[i] += delta;
    }

    int prefix(int end) const {
        int sum = 0;
        for (int i = end; i; i -= i & -i)
            sum += tree[i];
        return sum;
    }

    // Zero-based location of the element at the given one-based rank.
    int select(int rank) const {
        int pos = 0;
        for (int step = std::bit_floor(unsigned(tree.size() - 1)); step; step >>= 1) {
            int next = pos + step;
            if (next < int(tree.size()) && tree[next] < rank) {
                pos = next;
                rank -= tree[pos];
            }
        }
        return pos;
    }
};

Answers ranges(int n) {
    struct Query { int left, right, id; };
    vector<int> a(n), result(n);
    for (int &v : a)
        cin >> v;
    vector<Query> queries(n);
    for (int i = 0; i < n; ++i) {
        cin >> queries[i].left >> queries[i].right;
        queries[i].id = i;
    }
#if METHOD == 0
    // Count only the most recent occurrence of each value at this right end.
    std::sort(queries.begin(), queries.end(), [](Query x, Query y) {
        return x.right < y.right;
    });
    Fenwick active(n);
    vector<int> last(n, -1);
    int pos = 0;
    for (auto q : queries) {
        while (pos <= q.right) {
            int &prev = last[a[pos]];
            if (prev >= 0)
                active.add(prev, -1);
            active.add(pos, 1);
            prev = pos++;
        }
        result[q.id] = active.prefix(q.right + 1) - active.prefix(q.left);
    }
#else
    // Mo's algorithm with alternating traversal within consecutive blocks.
    int block = int(std::sqrt(n));
    std::sort(queries.begin(), queries.end(), [block](Query x, Query y) {
        int a = x.left / block, b = y.left / block;
        if (a != b)
            return a < b;
        return a % 2 ? x.right > y.right : x.right < y.right;
    });
    vector<int> count(n);
    int left = 0, right = -1, distinct = 0;
    for (auto q : queries) {
        while (left > q.left)
            distinct += count[a[--left]]++ == 0;
        while (right < q.right)
            distinct += count[a[++right]]++ == 0;
        while (left < q.left)
            distinct -= --count[a[left++]] == 0;
        while (right > q.right)
            distinct -= --count[a[right--]] == 0;
        result[q.id] = distinct;
    }
#endif
    Answers out;
    for (int v : result)
        out.emit(v);
    return out;
}

Answers lca(int n) {
    vector<int> parent(n), depth(n);
    for (int i = 1; i < n; ++i) {
        cin >> parent[i];
        depth[i] = depth[parent[i]] + 1;
    }
#if METHOD == 0
    int levels = std::bit_width(unsigned(n));
    vector<vector<int>> up(levels, vector<int>(n));
    up[0] = std::move(parent);
    for (int k = 1; k < levels; ++k)
        for (int i = 0; i < n; ++i)
            up[k][i] = up[k - 1][up[k - 1][i]];
    auto query = [&](int a, int b) {
        if (depth[a] < depth[b])
            std::swap(a, b);
        int gap = depth[a] - depth[b];
        for (int k = 0; gap; ++k, gap >>= 1)
            if (gap & 1)
                a = up[k][a];
        if (a == b)
            return a;
        for (int k = levels - 1; k >= 0; --k) {
            if (up[k][a] != up[k][b]) {
                a = up[k][a];
                b = up[k][b];
            }
        }
        return up[0][a];
    };
#else
    // Iterative Euler tour also handles a tree of depth n - 1.
    vector<vector<int>> children(n);
    for (int i = 1; i < n; ++i)
        children[parent[i]].push_back(i);
    vector<int> first(n), next_child(n), tour{0};
    int v = 0;
    while (true) {
        if (next_child[v] < int(children[v].size())) {
            v = children[v][next_child[v]++];
            first[v] = int(tour.size());
        } else if (v == 0) {
            break;
        } else {
            v = parent[v];
        }
        tour.push_back(v);
    }
    auto shallower = [&](int a, int b) {
        return depth[a] < depth[b] ? a : b;
    };
    int len = int(tour.size());
    vector<vector<int>> rmq;
    rmq.push_back(std::move(tour));
    for (int span = 2; span <= len; span *= 2) {
        rmq.emplace_back(len - span + 1);
        const auto &prev = rmq[rmq.size() - 2];
        for (int i = 0; i + span <= len; ++i)
            rmq.back()[i] = shallower(prev[i], prev[i + span / 2]);
    }
    auto query = [&](int a, int b) {
        int lo = first[a], hi = first[b];
        if (lo > hi)
            std::swap(lo, hi);
        int k = std::bit_width(unsigned(hi - lo + 1)) - 1;
        return shallower(rmq[k][lo], rmq[k][hi + 1 - (1 << k)]);
    };
#endif
    Answers out;
    for (int i = 0; i < n; ++i) {
        int a, b;
        cin >> a >> b;
        out.emit(query(a, b));
    }
    return out;
}

Answers match(int n) {
    std::string pattern, text;
    cin >> pattern >> text;
    int m = int(pattern.size());
    Answers out;
#if METHOD == 0
    vector<int> prefix(m);
    auto extend = [&](int j, char ch) {
        while (j && pattern[j] != ch)
            j = prefix[j - 1];
        return j + (pattern[j] == ch);
    };
    for (int i = 1; i < m; ++i)
        prefix[i] = extend(prefix[i - 1], pattern[i]);
    int j = 0;
    for (int i = 0; i < n; ++i) {
        j = extend(j, text[i]);
        if (j == m) {
            out.emit(i - m + 1);
            j = prefix[j - 1];
        }
    }
#else
    std::string s = pattern + '#' + text;
    vector<int> z(m + 1 + n);
    int left = 0, right = 0;
    for (int i = 1; i < m + 1 + n; ++i) {
        if (i < right)
            z[i] = std::min(right - i, z[i - left]);
        while (i + z[i] < m + 1 + n && s[z[i]] == s[i + z[i]])
            ++z[i];
        if (i + z[i] > right) {
            left = i;
            right = i + z[i];
        }
        if (i > m && z[i] == m)
            out.emit(i - m - 1);
    }
#endif
    return out;
}

Answers median(int n) {
    int width;
    cin >> width;
    vector<int> a(n);
    for (int &v : a)
        cin >> v;
    Answers out;
#if METHOD == 0
    std::multiset<int> low, high;
    for (int i = 0; i < n; ++i) {
        if (low.empty() || a[i] <= *low.rbegin())
            low.insert(a[i]);
        else
            high.insert(a[i]);
        if (i >= width) {
            int old = a[i - width];
            auto it = low.find(old);
            if (it != low.end())
                low.erase(it);
            else
                high.erase(high.find(old));
        }
        // Keep the extra element in low on odd-width windows.
        if (low.size() < high.size()) {
            low.insert(high.extract(high.begin()));
        } else if (low.size() > high.size() + 1) {
            high.insert(low.extract(std::prev(low.end())));
        }
        if (i + 1 >= width)
            out.emit(*low.rbegin());
    }
#else
    vector<int> values = a;
    std::sort(values.begin(), values.end());
    values.erase(std::unique(values.begin(), values.end()), values.end());
    for (int &v : a)
        v = int(std::lower_bound(values.begin(), values.end(), v) - values.begin());
    Fenwick freq(int(values.size()));
    for (int i = 0; i < n; ++i) {
        freq.add(a[i], 1);
        if (i >= width)
            freq.add(a[i - width], -1);
        if (i + 1 >= width)
            out.emit(values[freq.select((width + 1) / 2)]);
    }
#endif
    return out;
}

int main() {
    std::ios::sync_with_stdio(false);
    cin.tie(nullptr);
    std::string task;
    int n;
    if (!(cin >> task >> n) || n <= 0)
        return 1;
    Answers out;
    if (task == "ranges")
        out = ranges(n);
    else if (task == "lca")
        out = lca(n);
    else if (task == "match")
        out = match(n);
    else if (task == "median")
        out = median(n);
    else
        return 1;
    std::cout << out.hash << '\n';
}
