// Sum the numbers of successful membership queries over batches of requests.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

constexpr uint32_t batch = 4096;
constexpr uint32_t queries = 64;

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
        !count || count > 2097152 || (order != "uniform" && order != "local")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t identities = std::max(1u, n / 4);
    const bool local = order == "local";
    std::vector<uint32_t> ids(n), requests(n);
    for (auto& id : ids) id = draw(state, identities);
    for (uint32_t begin = 0; begin < n; begin += batch) {
        const uint32_t end = std::min(begin + batch, n);
        for (uint32_t i = begin; i < end; ++i) {
            requests[i] = local ? begin + draw(state, end - begin) : draw(state, n);
        }
    }

#ifdef MAPPED
    for (auto& key : requests) key = ids[key];
#endif
    std::vector<uint32_t> last(identities);
    uint64_t total = 0, serial = 0;
    for (uint32_t begin = 0; begin < n; begin += batch) {
        const uint32_t end = std::min(begin + batch, n);
        for (uint32_t i = begin; i < end; ++i) {
#ifdef MAPPED
            last[requests[i]] = i + 1;
#else
            last[ids[requests[i]]] = i + 1;
#endif
        }
        for (uint32_t q = 0; q < queries; ++q) {
            const uint32_t target = draw(state, identities);
            const uint32_t start = draw(state, end);
            ++serial;
            if (last[target] > start) total += serial;
        }
    }
    std::cout << total << '\n';
}
