// Traverse a ring in segments. Define INDEPENDENT to restart at each checkpoint.
#include <cstdint>
#include <iostream>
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
    if (!n || n > 1048576 || !steps || steps > 512 || n % steps ||
        !rounds || uint64_t(n) * rounds > (1u << 24)) return 1;

    const uint32_t segments = n / steps;
    std::vector<unsigned char> bytes(4 * (n + segments));
    if (!std::cin.read(reinterpret_cast<char*>(bytes.data()), bytes.size())) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    std::vector<uint32_t> links(n), starts(segments);
    for (uint32_t i = 0; i < n; ++i) {
        links[i] = word(bytes.data() + 4 * i);
        if (links[i] >= n) return 1;
    }
    for (uint32_t i = 0; i < segments; ++i) {
        starts[i] = word(bytes.data() + 4 * (n + i));
        if (starts[i] >= n) return 1;
    }

    // The registration checks checkpoint consistency independently.
    // Each binary must consume every checkpoint for the answer.
    uint64_t sum = 0, query = 0;
    uint32_t vertex = starts.front();
    for (uint32_t r = 0; r < rounds; ++r) {
        for (uint32_t seed : starts) {
#ifdef INDEPENDENT
            vertex = seed;
#endif
            for (uint32_t j = 0; j < steps; ++j) vertex = links[vertex];
            sum += ++query * (seed + 1) * (vertex + 1);
        }
    }
    std::cout << sum << '\n';
}
