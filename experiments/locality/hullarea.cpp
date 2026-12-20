// Twice the convex hull area of grid points or points on y = x^2.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

using std::int64_t;
using std::uint32_t;
using Point = std::pair<int64_t, int64_t>;

static bool number(uint32_t& value) {
    std::string token;
    if (!(std::cin >> token)) return false;
    const char* end = token.data() + token.size();
    auto [p, error] = std::from_chars(token.data(), end, value);
    return error == std::errc{} && p == end;
}

// x < 2^16 and y < 2^32, so both the determinant and twice the
// bounding rectangle area fit in 49 bits.
static int64_t cross(Point a, Point b, Point c) {
    return (b.first - a.first) * (c.second - a.second)
         - (b.second - a.second) * (c.first - a.first);
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, shape, state;
    if (!number(n) || !number(shape) || !number(state) ||
        n < 1 || n > 65536 || shape > 1) return 1;
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;

    std::vector<Point> points(n);
    for (auto& p : points) {
        state = state * 1664525u + 1013904223u;
        const int64_t x = state >> 16;
        p = shape ? Point{x, x * x} : Point{x / 256, x % 256};
    }
#ifdef GRAHAM
    // The leftmost, then lowest pivot keeps all rays in one half-plane.
    // Lexicographic order breaks ties along a ray from near to far.
    const Point pivot = *std::min_element(points.begin(), points.end());
    std::sort(points.begin(), points.end(), [pivot](Point a, Point b) {
        const int64_t turn = cross(pivot, a, b);
        return turn ? turn > 0 : a < b;
    });
#else
    std::sort(points.begin(), points.end());
#endif
    points.erase(std::unique(points.begin(), points.end()), points.end());

    std::vector<Point> hull;
    hull.reserve(n + 1);
    auto append = [&](Point p, std::size_t start) {
        while (hull.size() >= start + 2 && cross(hull[hull.size() - 2], hull.back(), p) <= 0)
            hull.pop_back();
        hull.push_back(p);
    };
    for (Point p : points) append(p, 0);
#ifndef GRAHAM
    const auto upper = hull.size() - 1;
    for (auto it = points.rbegin() + 1; it != points.rend(); ++it) append(*it, upper);
#endif
    int64_t area = 0;
    for (std::size_t i = 2; i < hull.size(); ++i)
        area += cross(hull[0], hull[i - 1], hull[i]);
    std::cout << area << '\n';
}
