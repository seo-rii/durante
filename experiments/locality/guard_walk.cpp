// Read little-endian words. Define UNCHECKED to omit only the per-step check.
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;

static uint32_t word(const unsigned char* p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

int main() {
    std::ios::sync_with_stdio(false);
    unsigned char header[12];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t n = word(header), queries = word(header + 4), steps = word(header + 8);
    if (!n || n > 491520 || !queries || queries > 65537 || !steps || steps > 193) return 1;

    std::vector<unsigned char> bytes(4 * n);
    if (!std::cin.read(reinterpret_cast<char*>(bytes.data()), bytes.size())) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    std::vector<uint32_t> links;
    links.reserve(n);
    for (uint32_t i = 0; i < n; ++i) {
        const uint32_t next = word(bytes.data() + 4 * i);
        if (next >= n) return 1;
        links.push_back(next);
    }

    std::uint64_t hash = 14695981039346656037ULL;
    for (uint32_t q = 0; q < queries; ++q) {
        uint32_t vertex = q % n;
        for (uint32_t step = 0; step < steps; ++step) {
#ifdef UNCHECKED
            vertex = links[vertex];
#else
            vertex = links.at(vertex);
#endif
        }
        hash = (hash ^ vertex) * 1099511628211ULL;
    }
    std::cout << hash << '\n';
}
