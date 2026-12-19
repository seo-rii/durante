// Count all overlapping occurrences and sum their one-based starting positions.
#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

static std::pair<std::size_t, std::uint64_t> matches(const std::string& text, const std::string& pattern) {
    const std::size_t m = pattern.size();
    std::size_t count = 0;
    std::uint64_t sum = 0;
#ifdef HORSPOOL
    std::array<std::size_t, 256> skip;
    skip.fill(m);
    for (std::size_t j = 0; j + 1 < m; ++j)
        skip[static_cast<unsigned char>(pattern[j])] = m - 1 - j;
    for (std::size_t end = m; end <= text.size(); end += skip[static_cast<unsigned char>(text[end - 1])]) {
        std::size_t j = m;
        while (j && pattern[j - 1] == text[end - m + j - 1]) --j;
        if (!j) {
            ++count;
            sum += end - m + 1;
        }
    }
#else
    std::vector<std::size_t> prefix(m);
    for (std::size_t i = 1, j = 0; i < m; ++i) {
        while (j && pattern[j] != pattern[i]) j = prefix[j - 1];
        if (pattern[j] == pattern[i]) ++j;
        prefix[i] = j;
    }
    std::size_t j = 0;
    for (std::size_t i = 0; i < text.size(); ++i) {
        while (j && pattern[j] != text[i]) j = prefix[j - 1];
        if (pattern[j] == text[i]) ++j;
        if (j == m) {
            ++count;
            sum += i + 2 - m;
            j = prefix[m - 1];
        }
    }
#endif
    return {count, sum};
}

static bool valid(const std::string& word, std::size_t limit) {
    return word.size() <= limit && std::all_of(word.begin(), word.end(),
        [](char c) { return 'A' <= c && c <= 'Z'; });
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string text, pattern;
    if (!(std::cin >> text >> pattern) || !valid(text, 786432) || !valid(pattern, 128)) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    const auto [count, sum] = matches(text, pattern);
    std::cout << count << ' ' << sum << '\n';
}
