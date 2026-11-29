#include "common.hpp"
#include <algorithm>
#include <numeric>

struct Walk { std::uint64_t steps; int vertex; int output; };

static int finish(const int* next, int vertex, std::uint64_t steps) {
    while (steps--) vertex = next[vertex];
    return vertex;
}

int main() {
    const auto input = read_input();
    const int* next = input.next.data();
    std::vector<Walk> work;
    std::vector<int> answer(input.queries.size());
    for (int i = 0; i < static_cast<int>(input.queries.size()); ++i) {
        const auto q = input.queries[i];
        work.push_back({bounded_steps(input.next, q), q.start, i});
    }
    std::stable_sort(work.begin(), work.end(), [](const Walk& a, const Walk& b) {
        return a.steps < b.steps;
    });
    size_t i = 0;
#if LANES == 4
    for (; i + 4 <= work.size(); i += 4) {
        const Walk* w = work.data() + i;
        int a = w[0].vertex, b = w[1].vertex, c = w[2].vertex, d = w[3].vertex;
        for (auto rounds = w[0].steps; rounds > 0; --rounds) {
            a = next[a];
            b = next[b];
            c = next[c];
            d = next[d];
        }
        const int vertices[] = {a, b, c, d};
        for (int lane = 0; lane < 4; ++lane) {
            answer[w[lane].output] = finish(next, vertices[lane], w[lane].steps - w[0].steps);
        }
    }
#elif LANES != 1
#error Unsupported lane count
#endif
    for (; i < work.size(); ++i) {
        const auto& w = work[i];
        answer[w.output] = finish(next, w.vertex, w.steps);
    }
    for (int vertex : answer) std::cout << vertex + 1 << '\n';
}
