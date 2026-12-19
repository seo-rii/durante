// Count unordered pairs within a closed Euclidean distance threshold.
#include <cmath>
#include <iostream>
#include <vector>

struct Point {
    double x, y;
};

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, r;
    if (!(std::cin >> n >> r) || n < 1 || n > 4096 || r < 0 || r > 3000000) return 1;
    std::vector<Point> points(n);
    for (auto& p : points) {
        int x, y;
        if (!(std::cin >> x >> y) || x < -1000000 || x > 1000000 ||
            y < -1000000 || y > 1000000) return 1;
        p.x = x;
        p.y = y;
    }
    char extra;
    if (std::cin >> extra || !std::cin.eof() || std::cin.bad()) return 1;
    const double radius = r;
    int count = 0;
    for (int i = 0; i < n; ++i) {
        for (int j = i + 1; j < n; ++j) {
            const double dx = points[j].x - points[i].x;
            const double dy = points[j].y - points[i].y;
            const double square = dx * dx + dy * dy;
#ifdef SQUARED
            count += square <= radius * radius;
#else
            count += std::sqrt(square) <= radius;
#endif
        }
    }
    std::cout << count << '\n';
}
