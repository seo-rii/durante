// Accumulate the sum of squared signed balances after every transfer.
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int64_t;
using std::uint64_t;

static bool number(uint64_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, accounts, state;
    std::string mode;
    if (!number(n) || !number(accounts) || !(std::cin >> mode) || !number(state) ||
        !n || n > 786432 || accounts < 16 || accounts > 1048576 || !std::has_single_bit(accounts) ||
        (mode != "hubs" && mode != "full") || !state) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint64_t mask = accounts - 1, targets = mode == "hubs" ? 15 : mask;
    std::vector<int64_t> balance(accounts);
    int64_t answer = 0;
#ifndef WEIGHTED
    int64_t current = 0;
#endif
    for (int64_t left = static_cast<int64_t>(n); left > 0; --left) {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        const uint64_t a = (state >> 44) & mask, b = (state >> 24) & targets;
        const int64_t amount = 1 + ((state >> 8) & 65535) % 3;
        int64_t delta = 0;
        if (a != b) {
            delta = 2 * amount * (balance[b] - balance[a] + amount);
            balance[a] -= amount;
            balance[b] += amount;
        }
#ifdef WEIGHTED
        // This change contributes to every remaining snapshot, including this one.
        answer += left * delta;
#else
        current += delta;
        answer += current;
#endif
    }
    std::cout << answer << '\n';
}
