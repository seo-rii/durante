// Count pairs of rounds where team B has a higher combined win rate.
#include <cstdint>
#include <iostream>
#include <vector>

#ifdef CROSS
using Value = std::int64_t;
#else
using Value = double;
#endif

struct Round {
    Value a_wins, a_games, b_wins, b_games;
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n) || n < 1 || n > 4096) return 1;
    std::vector<Round> rounds(n);
    for (auto& r : rounds) {
        int a, b, c, d;
        if (!(std::cin >> a >> b >> c >> d) || b < 1 || b > 10000000 || a < 0 || a > b ||
            d < 1 || d > 10000000 || c < 0 || c > d) return 1;
        r = {Value(a), Value(b), Value(c), Value(d)};
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    int count = 0;
    for (int i = 0; i < n; ++i) {
        for (int j = i + 1; j < n; ++j) {
            const Value a = rounds[i].a_wins + rounds[j].a_wins;
            const Value b = rounds[i].a_games + rounds[j].a_games;
            const Value c = rounds[i].b_wins + rounds[j].b_wins;
            const Value d = rounds[i].b_games + rounds[j].b_games;
#ifdef CROSS
            count += c * b > a * d;
#else
            count += c / d > a / b;
#endif
        }
    }
    std::cout << count << '\n';
}
