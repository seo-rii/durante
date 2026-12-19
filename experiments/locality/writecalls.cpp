// A light starts off. Emit its state after each hold (0) or toggle (1).
#include <algorithm>
#include <cerrno>
#include <unistd.h>

int main() {
    char line[49152 + 1];
    size_t length = 0;
    for (;;) {
        const ssize_t n = read(STDIN_FILENO, line + length, sizeof line - length);
        if (n < 0) {
            if (errno == EINTR) continue;
            return 1;
        }
        if (n == 0) break;
        length += n;
        if (length == sizeof line) return 1;
    }
    if (length < 2 || line[length - 1] != '\n') return 1;
    char light = '0';
    for (size_t i = 0; i + 1 < length; ++i) {
        if (line[i] != '0' && line[i] != '1') return 1;
        light ^= line[i] - '0';
        line[i] = light;
    }

#ifdef BUFFERED
    constexpr size_t chunk = 4096;
#else
    constexpr size_t chunk = 1;
#endif
    size_t sent = 0;
    while (sent < length) {
        const ssize_t n = write(STDOUT_FILENO, line + sent, std::min(chunk, length - sent));
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return 1;
        sent += n;
    }
}
