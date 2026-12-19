// Four riders must pay each gate's net fuel cost without running out.
#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;

struct Gate {
    uint32_t next;
    int32_t cost;
};
static_assert(sizeof(Gate) == 8);

struct Rider {
    uint32_t position;
    int32_t used, reserve;

    void advance(const std::vector<Gate>& gates) {
        const auto& gate = gates[position];
        position = gate.next;
        used += gate.cost;
        reserve = std::max(reserve, used);
    }
};

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, steps, seed, shuffled;
    if (!read_number(n) || !read_number(steps) || !read_number(seed) || !read_number(shuffled) ||
        !std::has_single_bit(n) || n < 4 || n > 2097152 || steps < 1 || steps > 2097152 || shuffled > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    auto slot = [=](uint32_t i) {
        if (!shuffled) return i;
        uint32_t x = (i * 2654435761u + seed) & (n - 1);
        x = ((x ^ (x >> 7)) * 2246822507u) & (n - 1);
        return x ^ (x >> 12);
    };
    std::vector<Gate> gates(n);
    std::array<Rider, 4> riders{};
    uint32_t state = seed;
    const uint32_t length = n / 4;
    for (uint32_t r = 0; r < 4; ++r) {
        const uint32_t start = r * length;
        uint32_t here = slot(start);
        riders[r].position = here;
        for (uint32_t j = 0; j < length; ++j) {
            uint32_t next = slot(start + ((j + 1) & (length - 1)));
            state = state * 1103515245u + 12345u;
            gates[here] = {next, 2 * static_cast<int32_t>(state >> 24) - 255};
            here = next;
        }
    }

#ifdef INTERLEAVED
    for (uint32_t step = 0; step < steps; ++step) {
        riders[0].advance(gates);
        riders[1].advance(gates);
        riders[2].advance(gates);
        riders[3].advance(gates);
    }
#else
    for (auto& rider : riders)
        for (uint32_t step = 0; step < steps; ++step)
            rider.advance(gates);
#endif
    std::cout << riders[0].reserve << ' ' << riders[1].reserve << ' '
              << riders[2].reserve << ' ' << riders[3].reserve << '\n';
}
