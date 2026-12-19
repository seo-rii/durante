// Sort unsigned keys and weight every key by its one-based rank.
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool read_number(uint64_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

#ifdef BYTE
static void byte_sort(std::vector<uint32_t>& keys) {
    std::vector<uint32_t> scratch(keys.size());
    for (unsigned shift = 0; shift < 32; shift += 8) {
        auto digit = [shift](uint32_t key) { return (key >> shift) & 255; };
        std::array<std::size_t, 256> next{};
        for (auto key : keys) ++next[digit(key)];
        std::size_t start = 0;
        for (auto& count : next) {
            const auto length = count;
            count = start;
            start += length;
        }
        for (auto key : keys) scratch[next[digit(key)]++] = key;
        keys.swap(scratch);
    }
}
#endif

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, state;
    if (!read_number(n) || !read_number(state) || n < 1 || n > 1048576) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> keys;
    keys.reserve(n);
    for (uint64_t i = 0; i < n; ++i) {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        keys.push_back(state >> 32);
    }
#ifdef BYTE
    byte_sort(keys);
#else
    std::sort(keys.begin(), keys.end());
#endif
    uint64_t checksum = 0;
    for (uint64_t i = 0; i < n; ++i) checksum += (i + 1) * keys[i];
    std::cout << checksum << '\n';
}
