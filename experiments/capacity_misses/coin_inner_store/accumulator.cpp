#include <algorithm>
#include <iostream>
#include <vector>

int main() {
    int target, count;
    if (!(std::cin >> target >> count) || target < 0 || count <= 0) return 1;
    std::vector<int> coins(count);
    for (int& coin : coins) {
        if (!(std::cin >> coin) || coin <= 0) return 1;
    }

    std::vector<int> dp(target + 1, target + 1);
    dp[0] = 0;
    for (int value = 1; value <= target; ++value) {
        int best = target + 1;
        for (int coin : coins)
            if (coin <= value)
                best = std::min(best, dp[value - coin] + 1);
        dp[value] = best;
    }
    std::cout << (dp[target] > target ? -1 : dp[target]) << '\n';
}
