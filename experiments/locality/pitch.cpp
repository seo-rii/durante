// Compare interleaved recording channels with a calibrated reference.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::int32_t;
using std::size_t;
using std::uint32_t;
using std::uint64_t;

static bool read_words(std::vector<int32_t>& v, uint32_t limit) {
    if (!std::cin.read(reinterpret_cast<char*>(v.data()), v.size() * sizeof(int32_t))) return false;
    for (auto x : v) {
        if (uint32_t(x) > limit) return false;
    }
    return true;
}

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[4];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const size_t n = header[0], channels = header[1], pitch = header[2], q = header[3];
    if (!n || n > 1024 || !channels || channels > 1024 || !pitch || channels % pitch ||
        !q || q > 256 || n * channels * q > (1u << 24)) return 1;
    std::vector<int32_t> reference(n), offsets(q), recording(n * channels);
    if (!read_words(reference, 4095) || !read_words(offsets, 31) || !read_words(recording, 4095) ||
        std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;

    uint64_t total = 0;
    for (int32_t offset : offsets) {
        for (size_t ch = 0; ch < channels; ++ch) {
            const size_t start = (ch / pitch) * (pitch * n) + ch % pitch;
            uint64_t error = 0;
            for (size_t i = 0; i < n; ++i) {
#ifdef CHECKED
                const int32_t value = recording.at(start + i * pitch);
#else
                const int32_t value = recording[start + i * pitch];
#endif
                const int32_t delta = value - reference[i] - offset;
                error += uint64_t(delta * delta);
            }
            total += (ch + 1) * error;
        }
    }
    std::cout << total << '\n';
}
