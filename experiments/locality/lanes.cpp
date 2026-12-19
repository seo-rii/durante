// Sum travel and waiting times for departures assigned cyclically to routes.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

using std::uint32_t;
using std::uint64_t;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

struct Gate {
    uint32_t travel;
    uint32_t opening;

    uint32_t cross(uint32_t t) const { return std::max(t + travel, opening); }
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, width, stages, state;
    if (!number(n) || !number(width) || !number(stages) || !number(state) ||
        n < 1 || n > 2097152 || width < 1 || width > 1024 || n % width || stages > 8) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<uint32_t> arrivals(n);
    std::iota(arrivals.begin(), arrivals.end(), 0u);
    std::vector<Gate> gates(width);
    auto next = [&]() { return state = state * 1664525u + 1013904223u; };
    for (uint32_t stage = 0; stage < stages; ++stage) {
        for (auto& gate : gates) {
            gate.travel = next() >> 24;
            gate.opening = (uint64_t(next()) * n) >> 32;
        }
#ifdef SWEEP
        for (uint32_t base = 0; base < n; base += width)
            for (uint32_t lane = 0; lane < width; ++lane)
                arrivals[base + lane] = gates[lane].cross(arrivals[base + lane]);
#else
        for (uint32_t lane = 0; lane < width; ++lane) {
            Gate gate = gates[lane];
            for (uint32_t i = lane; i < n; i += width)
                arrivals[i] = gate.cross(arrivals[i]);
        }
#endif
    }

    uint64_t total = 0, weighted = 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint64_t delay = arrivals[i] - i;
        total += delay;
        weighted += (i + 1) * delay;
    }
    std::cout << total << ' ' << weighted << '\n';
}
