// Count shortest paths from (0,0) to (n,n) modulo a prime.
#include <cstdint>
#include <iostream>
#include <vector>

using Count = std::uint32_t;
constexpr Count modulus = 1'000'000'007;

static Count add(Count a, Count b) {
    const Count sum = a + b;
    return sum >= modulus ? sum - modulus : sum;
}

#ifdef DIAGONAL
static Count solve(int n) {
    std::vector<Count> prev(n + 1), next(n + 1);
    prev[0] = 1;
    // Along x + y = d, index cells in order of increasing x.
    for (int d = 1; d <= n; ++d) {
        next[0] = next[d] = 1;
        for (int i = 1; i < d; ++i)
            next[i] = add(prev[i - 1], prev[i]);
        prev.swap(next);
    }
    // Past the widest diagonal the smallest x increases by one at each step.
    for (int width = n; width > 0; --width) {
        for (int i = 0; i < width; ++i)
            next[i] = add(prev[i], prev[i + 1]);
        prev.swap(next);
    }
    return prev[0];
}
#else
static Count solve(int n) {
    std::vector<Count> row(n + 1, 1);
    for (int y = 1; y <= n; ++y) {
        Count left = 1;
        for (int x = 1; x <= n; ++x) {
            left = add(left, row[x]);
            row[x] = left;
        }
    }
    return row[n];
}
#endif

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n;
    if (!(std::cin >> n) || n < 0 || n > 6144)
        return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad())
        return 1;
    std::cout << solve(n) << '\n';
}
