// Visit every starting vertex once per round. Define LIFT for binary lifting.
#include <cstdint>
#include <iostream>
#include <utility>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static uint32_t word(const unsigned char* p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

int main() {
    std::ios::sync_with_stdio(false);
    unsigned char header[12];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t n = word(header), steps = word(header + 4), rounds = word(header + 8);
    if (!n || n > 1048576 || !steps || steps > 512 || !rounds || rounds > 256) return 1;

    std::vector<unsigned char> bytes(4 * n);
    if (!std::cin.read(reinterpret_cast<char*>(bytes.data()), bytes.size())) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    std::vector<uint32_t> links;
    links.reserve(n);
    for (uint32_t v = 0; v < n; ++v) {
        const uint32_t next = word(bytes.data() + 4 * v);
        if (next >= n) return 1;
        links.push_back(next);
    }

#ifdef LIFT
    std::vector<std::vector<uint32_t>> table;
    table.push_back(std::move(links));
    for (uint32_t bit = 2; bit <= steps; bit <<= 1) {
        const auto& prev = table.back();
        std::vector<uint32_t> row;
        row.reserve(n);
        for (uint32_t next : prev) row.push_back(prev[next]);
        table.push_back(std::move(row));
    }
#endif

    uint64_t sum = 0;
    for (uint32_t i = 0; i < n * rounds; ++i) {
        uint32_t v = i % n;
#ifdef LIFT
        uint32_t bits = steps;
        for (const auto& row : table) {
            if (bits & 1) v = row[v];
            bits >>= 1;
        }
#else
        for (uint32_t step = 0; step < steps; ++step) v = links[v];
#endif
        sum += uint64_t(i + 1) * (v + 1);
    }
    std::cout << sum << '\n';
}
