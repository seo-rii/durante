// Count connected components of ones. A zero border excludes both wraparound and diagonals.
#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

#ifdef DSU
static int root(std::vector<int>& parent, int i) {
    while (parent[i] >= 0) {
        int p = parent[i];
        if (parent[p] >= 0) parent[i] = parent[p];
        i = parent[i];
    }
    return i;
}
#endif

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::uint32_t n;
    if (!std::cin.read(reinterpret_cast<char*>(&n), sizeof n) || !n || n > 1856) return 1;
    const int stride = n + 2;
    const int end = stride * (stride - 1);
    std::vector<unsigned char> land(stride * stride);
    for (int i = stride; i < end; i += stride) {
        if (!std::cin.read(reinterpret_cast<char*>(land.data() + i + 1), n)) return 1;
    }
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    for (auto cell : land) if (cell > 1) return 1;

    int count = 0;
#ifdef DSU
    // Each root stores minus its component size. Visit each land edge once.
    std::vector<int> parent(land.size(), -1);
    for (int i = stride; i < end; ++i) {
        if (!land[i]) continue;
        ++count;
        for (int j : {i - stride, i - 1}) {
            if (!land[j]) continue;
            int a = root(parent, i), b = root(parent, j);
            if (a == b) continue;
            if (parent[a] > parent[b]) std::swap(a, b);
            parent[a] += parent[b];
            parent[b] = a;
            --count;
        }
    }
#else
    std::vector<int> queue;
    for (int i = stride; i < end; ++i) {
        if (!land[i]) continue;
        ++count;
        queue.clear();
        queue.push_back(i);
        land[i] = 0;
        for (std::size_t head = 0; head < queue.size(); ++head) {
            int p = queue[head];
            for (int j : {p - stride, p + stride, p - 1, p + 1}) {
                if (!land[j]) continue;
                land[j] = 0;
                queue.push_back(j);
            }
        }
    }
#endif
    std::cout << count << '\n';
}
