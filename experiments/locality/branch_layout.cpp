// Classify binary keys using two layouts of the same decision tree.
#include <array>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;
using std::uint64_t;
using Node = std::array<int32_t, 2>;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static Node children(uint32_t id, int32_t left, int32_t right) {
    return id % 5 == 2 || id % 5 == 4 ? Node{right, left} : Node{left, right};
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t depth, count, varying, state;
    if (!number(depth) || !number(count) || !number(varying) || !number(state) ||
        depth < 2 || depth > 19 || !count || count > 131072 || varying > depth || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t limit = 1u << depth;
    auto leaf = [limit](uint32_t id) {
        return id >= limit || (id >= limit / 2 && id % 3 == 0);
    };
    std::vector<Node> tree;
    tree.reserve(limit - 1);
#ifdef PREORDER
    auto build = [&](auto&& self, uint32_t id) -> int32_t {
        if (leaf(id)) return -int32_t(id);
        int32_t row = tree.size();
        tree.emplace_back();
        int32_t left = self(self, 2 * id);
        int32_t right = self(self, 2 * id + 1);
        tree[row] = children(id, left, right);
        return row;
    };
    build(build, 1);
#else
    // Logical children are discovered in increasing order before slot reversal.
    int32_t next = 1;
    auto link = [&](uint32_t id) { return leaf(id) ? -int32_t(id) : next++; };
    for (uint32_t id = 1; id < limit; ++id) {
        if (leaf(id)) continue;
        int32_t left = link(2 * id);
        int32_t right = link(2 * id + 1);
        tree.push_back(children(id, left, right));
    }
#endif

    uint64_t sum = 0, steps = 0;
    const uint32_t mask = (1u << varying) - 1;
    for (uint32_t i = 1; i <= count; ++i) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        uint32_t key = state & mask, remaining = depth;
        int32_t row = 0;
        do {
            row = tree[row][(key >> --remaining) & 1];
        } while (row >= 0);
        sum += uint64_t(i) * uint32_t(-row);
        steps += depth - remaining;
    }
    std::cout << sum << ' ' << steps << '\n';
}
