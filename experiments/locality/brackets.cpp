// Count balanced substrings by their last character.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string text;
    if (!std::getline(std::cin, text) || text.empty() || text.size() > 1048576 ||
        std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad() ||
        !std::all_of(text.begin(), text.end(), [](char c) { return c == '(' || c == ')'; }))
        return 1;

    std::uint64_t total = 0;
#ifdef JUMP
    struct Suffix { uint32_t start, count; };
    std::vector<Suffix> dp;
    dp.reserve(text.size() + 1);
    dp.push_back({0, 0});
    for (uint32_t i = 0; i < text.size(); ++i) {
        uint32_t start = dp.back().start;
        if (text[i] == ')' && start && text[start - 1] == '(') {
            Suffix before = dp[start - 1];
            dp.push_back({before.start, before.count + 1});
            total += before.count + 1;
        } else {
            dp.push_back({i + 1, 0});
        }
    }
#else
    std::vector<uint32_t> stack;
    stack.reserve(text.size());
    uint32_t count = 0;
    for (char c : text) {
        if (c == '(') {
            stack.push_back(count);
            count = 0;
        } else if (!stack.empty()) {
            count = stack.back() + 1;
            stack.pop_back();
            total += count;
        } else {
            count = 0;
        }
    }
#endif
    std::cout << total << '\n';
}
