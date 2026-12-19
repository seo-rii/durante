// Minimum bytes rewritten when repeatedly replacing two files by their concatenation.
#include <algorithm>
#include <cstdint>
#include <functional>
#include <iostream>
#include <queue>
#include <utility>
#include <vector>

using std::uint64_t;

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n) || n < 1 || n > 192000) return 1;
    std::vector<uint64_t> files(n);
    for (auto& size : files) {
        int x;
        if (!(std::cin >> x) || x < 1 || x > 999999) return 1;
        size = x;
    }
    std::cin >> std::ws;
    if (!std::cin.eof() || std::cin.bad()) return 1;

    uint64_t total = 0;
#ifdef QUEUES
    std::sort(files.begin(), files.end());
    std::vector<uint64_t> merged;
    merged.reserve(n - 1);
    std::size_t i = 0, j = 0;
    // Every new sum is at least as large as the previous sum.
    auto take = [&]() {
        if (j == merged.size() || (i < files.size() && files[i] <= merged[j])) return files[i++];
        return merged[j++];
    };
    for (int round = 1; round < n; ++round) {
        uint64_t sum = take();
        sum += take();
        total += sum;
        merged.push_back(sum);
    }
#else
    std::priority_queue<uint64_t, std::vector<uint64_t>, std::greater<uint64_t>> heap(
        std::greater<uint64_t>{}, std::move(files));
    while (heap.size() > 1) {
        uint64_t sum = heap.top();
        heap.pop();
        sum += heap.top();
        heap.pop();
        total += sum;
        heap.push(sum);
    }
#endif
    std::cout << total << '\n';
}
