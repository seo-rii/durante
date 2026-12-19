// Longest common subsequence of two uppercase words.
#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

static unsigned length(const std::string& a, const std::string& b) {
#ifdef BITS
    using Word = std::uint64_t;
    const auto words = (b.size() + 63) / 64;
    std::vector<Word> row(words);
    std::vector<std::vector<Word>> masks(26, row);
    for (std::size_t j = 0; j < b.size(); ++j)
        masks[b[j] - 'A'][j / 64] |= Word{1} << (j % 64);

    for (char c : a) {
        const auto& mask = masks[c - 'A'];
        // Each set bit marks an increase in LCS length along the row.
        Word carry = 1, borrow = 0;
        for (std::size_t j = 0; j < words; ++j) {
            const Word old = row[j], x = old | mask[j], y = (old << 1) | carry;
            carry = old >> 63;
            const Word diff = x - y;
            row[j] = x & ~(diff - borrow);
            borrow = (x < y) | (diff < borrow);
        }
    }
    unsigned total = 0;
    for (Word w : row) total += std::popcount(w);
    return total;
#else
    std::vector<unsigned> row(b.size());
    for (char c : a) {
        unsigned diagonal = 0, left = 0;
        for (std::size_t j = 0; j < b.size(); ++j) {
            const unsigned up = row[j];
            left = c == b[j] ? diagonal + 1 : std::max(left, up);
            diagonal = up;
            row[j] = left;
        }
    }
    return row.back();
#endif
}

static bool valid(const std::string& word) {
    return word.size() <= 10000 && std::all_of(word.begin(), word.end(),
        [](char c) { return c >= 'A' && c <= 'Z'; });
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string a, b;
    if (!(std::cin >> a >> b) || !valid(a) || !valid(b)) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    std::cout << length(a, b) << '\n';
}
