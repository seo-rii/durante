// Apply a finite impulse response filter. Check every coefficient in time order.
#include <cstdint>
#include <iostream>
#include <vector>
#ifdef USE_FFT
#include <algorithm>
#include <bit>
#include <cmath>
#include <complex>
#include <numbers>
#endif

using std::uint32_t;
using std::uint64_t;

#ifdef USE_FFT
using Complex = std::complex<double>;

static void transform(std::vector<Complex>& values, const std::vector<Complex>& roots) {
    const uint32_t n = values.size();
    for (uint32_t i = 1, j = 0; i < n; ++i) {
        uint32_t bit = n / 2;
        while (j & bit) {
            j ^= bit;
            bit /= 2;
        }
        j ^= bit;
        if (i < j) std::swap(values[i], values[j]);
    }
    for (uint32_t width = 2; width <= n; width *= 2) {
        const uint32_t stride = n / width;
        for (uint32_t start = 0; start < n; start += width) {
            for (uint32_t j = 0; j < width / 2; ++j) {
                const Complex even = values[start + j];
                const Complex odd = values[start + j + width / 2] * roots[j * stride];
                values[start + j] = even + odd;
                values[start + j + width / 2] = even - odd;
            }
        }
    }
}
#endif

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    uint32_t n, m;
    if (!(std::cin >> n >> m) || !n || !m || n > 65536 || m > 608) return 1;
    std::vector<int> signal(n), filter(m);
    for (auto* series : {&signal, &filter}) {
        for (int& x : *series) {
            if (!(std::cin >> x) || x < -31 || x > 31) return 1;
        }
    }
    if (!(std::cin >> std::ws).eof() || std::cin.bad()) return 1;

    const uint32_t length = n + m - 1;
    std::vector<int> result(length);
#ifdef USE_FFT
    const uint32_t size = std::bit_ceil(length);
    std::vector<Complex> a(size), b(size), roots(size / 2);
    std::copy(signal.begin(), signal.end(), a.begin());
    std::copy(filter.begin(), filter.end(), b.begin());
    for (uint32_t i = 0; i < roots.size(); ++i)
        roots[i] = std::polar(1.0, -2 * std::numbers::pi * i / size);
    transform(a, roots);
    transform(b, roots);
    for (uint32_t i = 0; i < size; ++i) a[i] *= b[i];
    for (Complex& root : roots) root = std::conj(root);
    transform(a, roots);
    for (uint32_t i = 0; i < length; ++i)
        result[i] = std::lround(a[i].real() / size);
#else
    // Each coefficient accumulates at most 608 terms of magnitude at most 961.
    for (uint32_t i = 0; i < n; ++i)
        for (uint32_t j = 0; j < m; ++j)
            result[i + j] += signal[i] * filter[j];
#endif
    uint64_t checksum = 14695981039346656037ULL;
    for (int x : result)
        checksum = (checksum ^ static_cast<uint64_t>(x)) * 1099511628211ULL;
    std::cout << checksum << '\n';
}
