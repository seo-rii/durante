// Accumulate the weighted inspection codes directly or replace each record ID first.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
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

static uint32_t draw(uint64_t& state) {
    state = state * 6364136223846793005ULL + 1442695040888963407ULL;
    return state >> 32;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t count, state;
    std::string order;
    if (!number(count) || !(std::cin >> order) || !number(state) ||
        !count || count > 2097152 || (order != "linear" && order != "shuffled")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    std::vector<uint32_t> codes(n), ids(n);
    for (auto& code : codes) code = draw(state);
    std::iota(ids.begin(), ids.end(), 0u);
    if (order == "shuffled") {
        for (uint32_t size = n; size > 1; --size) {
            const uint32_t j = (uint64_t(draw(state)) * size) >> 32;
            std::swap(ids[size - 1], ids[j]);
        }
    }

#ifdef MAPPED
    for (auto& id : ids) id = codes[id];
#endif
    uint64_t total = 0;
    for (uint32_t i = 0; i < n; ++i) {
#ifdef MAPPED
        const uint32_t code = ids[i];
#else
        const uint32_t code = codes[ids[i]];
#endif
        total += uint64_t(i + 1) * code;
    }
    std::cout << total << '\n';
}
