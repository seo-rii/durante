#include <algorithm>
#include <iostream>
#include <set>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    int vertices, operations;
    if (!(std::cin >> vertices >> operations)) return 0;
    std::vector<std::set<int>> neighbors(vertices);
    std::vector<int> label(vertices);
    std::vector<int> pending;
    bool dirty = true;

    for (int i = 0; i < operations; ++i) {
        char op;
        int u, v;
        std::cin >> op >> u >> v;
        --u;
        --v;

        if (op == '+') {
            if (neighbors[u].insert(v).second) {
                if (u != v) neighbors[v].insert(u);
                dirty = true;
            }
        } else if (op == '-') {
            if (neighbors[u].erase(v)) {
                if (u != v) neighbors[v].erase(u);
                dirty = true;
            }
        } else if (op == '?') {
            if (dirty) {
                std::fill(label.begin(), label.end(), -1);
                for (int start = 0; start < vertices; ++start) {
                    if (label[start] != -1) continue;
                    label[start] = start;
                    pending.push_back(start);
                    while (!pending.empty()) {
                        int vertex = pending.back();
                        pending.pop_back();
                        for (int next : neighbors[vertex]) {
                            if (label[next] != -1) continue;
                            label[next] = start;
                            pending.push_back(next);
                        }
                    }
                }
                dirty = false;
            }
            std::cout << (label[u] == label[v] ? "YES\n" : "NO\n");
        }
    }
}
