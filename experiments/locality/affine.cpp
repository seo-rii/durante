// Advance a 64-bit affine recurrence by one or eight steps at a time.
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>

using std::uint64_t;

static bool read_number(uint64_t& value) {
    std::string word;
    if (!(std::cin >> word)) return false;
    const auto end = word.data() + word.size();
    auto [ptr, ec] = std::from_chars(word.data(), end, value);
    return ec == std::errc{} && ptr == end;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint64_t n, a, b, x;
    if (!read_number(n) || !read_number(a) || !read_number(b) || !read_number(x) ||
        n > 1'000'000'000) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

#ifdef COMPOSED
    // Composing x -> m*x+c with itself gives m*m*x + m*c+c.
    uint64_t m = a, c = b;
    for (int i = 0; i < 3; ++i) {
        c = m * c + c;
        m *= m;
    }
    while (n >= 8) {
        x = m * x + c;
        n -= 8;
    }
#endif
    while (n) {
        x = a * x + b;
        --n;
    }
    std::cout << x << '\n';
}
