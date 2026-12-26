// Count pairs of requests whose keys land in the same bucket.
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
        !count || count > 2097152 || (order != "global" && order != "local")) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = count;
    const uint32_t bucket_count = std::max(1u, n / 8);
    const uint32_t width = order == "local" ? 1024 : n;
    std::vector<uint32_t> buckets(n), requests(n);
    for (auto& bucket : buckets) bucket = draw(state, bucket_count);
    for (uint32_t first = 0; first < n; first += width) {
        const uint32_t len = std::min(width, n - first);
        for (uint32_t i = 0; i < len; ++i) requests[first + i] = first + draw(state, len);
    }

    std::vector<uint32_t> histogram(bucket_count);
#ifdef AGGREGATED
    std::vector<uint32_t> frequency(n);
    for (uint32_t key : requests) ++frequency[key];
    for (uint32_t key = 0; key < n; ++key) histogram[buckets[key]] += frequency[key];
#else
    for (uint32_t key : requests) ++histogram[buckets[key]];
#endif
    uint64_t total = 0;
    for (uint64_t hits : histogram) {
        if (hits > 1) total += hits * (hits - 1) / 2;
    }
    std::cout << total << '\n';
}
