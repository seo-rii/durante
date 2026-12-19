// Count nonempty palindromes by center and parity.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string text;
    if (!std::getline(std::cin, text) || text.empty() || text.size() > 262144 ||
        std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad() ||
        !std::all_of(text.begin(), text.end(), [](char c) { return 'a' <= c && c <= 'z'; }))
        return 1;

    const std::size_t n = text.size();
    std::uint64_t total = 0;
#ifdef MANACHER
    std::vector<std::size_t> radius(n);
#endif
    for (std::size_t odd = 0; odd <= 1; ++odd) {
#ifdef MANACHER
        std::size_t left = 0, right = 0;
#endif
        for (std::size_t i = 0; i < n; ++i) {
            // The current palindrome occupies [i + odd - r, i + r).
            std::size_t r = odd;
#ifdef MANACHER
            if (i < right) r = std::min(radius[left + right - i - odd], right - i);
#endif
            while (r < i + odd && i + r < n && text[i + odd - r - 1] == text[i + r]) ++r;
#ifdef MANACHER
            radius[i] = r;
            if (i + r > right) {
                left = i + odd - r;
                right = i + r;
            }
#endif
            total += r;
        }
    }
    std::cout << total << '\n';
}
