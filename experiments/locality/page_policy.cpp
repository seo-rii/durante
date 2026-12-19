#include <vector>
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstddef>

template <std::int32_t Initial, bool Total>
static long long scores(unsigned n) {
    std::vector<std::int32_t> table(n, Initial);
    long long answer = 0;
    for (unsigned j = 0; j < 64; ++j) {
        unsigned i;
        if (std::scanf("%u", &i) != 1) std::abort();
        answer += ++table[i % n];
    }
    if (Total) {
        for (auto value : table) answer += value;
    }
    return answer;
}
int main() {
    unsigned n, kind;
    if (std::scanf("%u%u", &kind, &n) != 2 || n == 0 || n > (1u << 24))
        return 1;
    long long answer;
    switch (kind) {
        case 0: answer = scores<0, false>(n); break;
        case 1: answer = scores<-1, false>(n); break;
        case 2: answer = scores<1000000007, false>(n); break;
        case 3: answer = scores<-1, true>(n); break;
        case 4: answer = scores<1000000007, true>(n); break;
        default: return 2;
    }
    std::printf("%lld\n", answer);
    return 0;
}
