// Sum the last event positions weighted by one-based owner IDs.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

static uint32_t draw(uint64_t& state, uint32_t bound) {
    state = state * 6364136223846793005ULL + 1442695040888963407ULL;
    return ((state >> 32) * bound) >> 32;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t count, state;
    std::string order;
    if (!number(count) || !(std::cin >> order) || !number(state) ||
        !count || count > 2097152 || (order != "uniform" && order != "popular")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t owners = std::max(1u, n / 8);
    const uint32_t narrow = std::max(1u, n / 256);
    const bool popular = order == "popular";
    std::vector<uint32_t> owner(n), events(n);
    for (auto& id : owner) id = draw(state, owners);
    for (uint32_t i = 0; i < n; ++i) {
        events[i] = draw(state, popular && (i + 1) % 16 ? narrow : n);
    }

    std::vector<uint32_t> last(owners);
#ifdef STAGED
    std::vector<uint32_t> latest(n);
    for (uint32_t i = 0; i < n; ++i) latest[events[i]] = i + 1;
    for (uint32_t key = 0; key < n; ++key) {
        auto& position = last[owner[key]];
        position = std::max(position, latest[key]);
    }
#else
    for (uint32_t i = 0; i < n; ++i) last[owner[events[i]]] = i + 1;
#endif
    uint64_t total = 0;
    for (uint32_t id = 0; id < owners; ++id) total += uint64_t(id + 1) * last[id];
    std::cout << total << '\n';
}
