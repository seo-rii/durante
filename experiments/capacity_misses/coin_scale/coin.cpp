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
#if defined(COIN_FIRST)
    for (int coin : coins)
        for (int value = coin; value <= target; ++value)
            dp[value] = std::min(dp[value], dp[value - coin] + 1);
#else
    for (int value = 1; value <= target; ++value)
        for (int coin : coins)
            if (coin <= value)
                dp[value] = std::min(dp[value], dp[value - coin] + 1);
#endif
    std::cout << (dp[target] > target ? -1 : dp[target]) << '\n';
}
