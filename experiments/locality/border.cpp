// Count occurrences of a pattern in a text, allowing overlaps.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

using std::uint32_t;

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string pattern, text;
    if (!std::getline(std::cin, pattern) || !std::getline(std::cin, text)) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    if (pattern.empty() || pattern.size() > 65536 || text.empty() || text.size() > (1u << 22)) return 1;
    for (auto* s : {&pattern, &text}) {
        for (char c : *s) if (c < 'a' || c > 'z') return 1;
    }

    const uint32_t m = pattern.size();
    uint32_t count = 0;
#ifdef USE_Z
    const std::string s = pattern + '#' + text;
    std::vector<uint32_t> z(s.size());
    // [left, right) is the match with the furthest endpoint seen so far.
    for (uint32_t i = 1, left = 0, right = 0; i < s.size(); ++i) {
        uint32_t len = i < right ? std::min(right - i, z[i - left]) : 0;
        while (i + len < s.size() && s[len] == s[i + len]) ++len;
        if (i + len > right) {
            left = i;
            right = i + len;
        }
        z[i] = len;
        // The unique separator prevents a full match inside the pattern.
        count += len == m;
    }
#else
    std::vector<uint32_t> prefix(m);
    auto advance = [&](uint32_t len, char c) {
        while (len && pattern[len] != c) len = prefix[len - 1];
        return len + (pattern[len] == c);
    };
    for (uint32_t i = 1; i < m; ++i)
        prefix[i] = advance(prefix[i - 1], pattern[i]);

    uint32_t matched = 0;
    for (char c : text) {
        matched = advance(matched, c);
        if (matched == m) {
            ++count;
            matched = prefix[m - 1];
        }
    }
#endif
    std::cout << count << '\n';
}
