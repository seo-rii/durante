// Sum negative balances on immutable account histories with shared opening entries.
#include <bit>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::int32_t;
using std::uint32_t;

struct Entry {
    uint32_t parent;
    int32_t change;
};
static_assert(sizeof(Entry) == 8);

static bool read_number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    auto end = token.data() + token.size();
    auto [p, ec] = std::from_chars(token.data(), end, value);
    return ec == std::errc{} && p == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t families, active, queries, seed, shuffled;
    if (!read_number(families) || !read_number(active) || !read_number(queries) ||
        !read_number(seed) || !read_number(shuffled) || !std::has_single_bit(families) ||
        families > 65536 || !std::has_single_bit(active) || active > families ||
        queries < 1 || queries > 262144 || shuffled > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    const uint32_t n = 64 * families;
    auto slot = [=](uint32_t i) {
        if (!shuffled) return i;
        uint32_t x = (i * 2246822519u + seed) & (n - 1);
        x = ((x ^ (x >> 11)) * 3266489917u) & (n - 1);
        return x ^ (x >> 7);
    };
    std::vector<Entry> ledger(n);
    uint32_t state = seed;
    for (uint32_t start = 0; start < n; start += 64) {
        uint32_t parent = n;
        for (uint32_t j = 0; j < 64; ++j) {
            if (j >= 16 && (j - 16) % 12 == 0) parent = slot(start + 15);
            state = state * 1664525u + 1013904223u;
            uint32_t at = slot(start + j);
            ledger[at] = {parent, static_cast<int32_t>(state >> 16) - 32768};
            parent = at;
        }
    }

#ifdef CACHED
    std::vector<int32_t> balances(n, INT32_MIN);
#endif
    uint32_t count = 0;
    std::int64_t total = 0;
    for (uint32_t i = 0; i < queries; ++i) {
        uint32_t account = (i * 2654435761u + seed) & (4 * active - 1);
        uint32_t at = slot(64 * (account / 4) + 27 + 12 * (account % 4));
        int32_t balance = 0;
#ifdef CACHED
        uint32_t path[28], depth = 0;
        while (at != n && balances[at] == INT32_MIN) {
            path[depth++] = at;
            at = ledger[at].parent;
        }
        if (at != n) balance = balances[at];
        while (depth) {
            at = path[--depth];
            balance += ledger[at].change;
            balances[at] = balance;
        }
#else
        while (at != n) {
            balance += ledger[at].change;
            at = ledger[at].parent;
        }
#endif
        if (balance < 0) {
            ++count;
            total += static_cast<std::int64_t>(-balance) * (i + 1);
        }
    }
    std::cout << count << ' ' << total << '\n';
}
