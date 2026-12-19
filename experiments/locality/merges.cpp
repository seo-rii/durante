// Merge sorted event streams by keeping just the next event from each one.
#include <algorithm>
#include <bit>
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
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t k, n, order;
    if (!number(k) || !number(n) || !number(order)) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    if (!std::has_single_bit(k) || k > 65536 || n < k || n > (1u << 18) || n % k || order > 1) return 1;

    const uint32_t len = n / k;
    auto event = [=](uint32_t stream, uint32_t offset) {
        uint64_t time = order ? offset * k + stream : stream * len + offset;
        return (time << 32) | stream;
    };
    std::vector<uint32_t> next(k);
#ifdef TREE
    std::vector<uint64_t> tree(2 * k);
    auto update = [&](uint32_t i) { tree[i] = std::min(tree[2 * i], tree[2 * i + 1]); };
    for (uint32_t i = 0; i < k; ++i) tree[k + i] = event(i, 0);
    for (uint32_t i = k - 1; i; --i) update(i);
#else
    std::vector<uint64_t> first(k);
    for (uint32_t i = 0; i < k; ++i) first[i] = event(i, 0);
    std::priority_queue<uint64_t, std::vector<uint64_t>, std::greater<>> heap({}, std::move(first));
#endif

    uint64_t streams = 0, offsets = 0;
    for (uint64_t rank = 1; rank <= n; ++rank) {
#ifdef TREE
        uint32_t id = static_cast<uint32_t>(tree[1]);
#else
        uint32_t id = static_cast<uint32_t>(heap.top());
        heap.pop();
#endif
        uint32_t pos = ++next[id];
        streams += rank * (id + 1);
        offsets += rank * pos;
#ifdef TREE
        uint32_t leaf = k + id;
        tree[leaf] = pos == len ? UINT64_MAX : event(id, pos);
        for (uint32_t i = leaf / 2; i; i /= 2) update(i);
#else
        if (pos < len) heap.push(event(id, pos));
#endif
    }
    std::cout << streams << ' ' << offsets << '\n';
}
