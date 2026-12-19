// Longest run of ones in one line of ASCII bits.
#include <cerrno>
#include <cstdio>
#include <unistd.h>

int main() {
#ifdef BUFFERED
    char data[4096];
#else
    char data[1];
#endif
    unsigned length = 0, run = 0, best = 0;
    bool ended = false;
    for (;;) {
        const ssize_t n = read(STDIN_FILENO, data, sizeof data);
        if (n < 0) {
            if (errno == EINTR) continue;
            return 1;
        }
        if (n == 0) break;
        for (ssize_t i = 0; i < n; ++i) {
            if (ended) return 1;
            if (data[i] == '\n') {
                ended = true;
                continue;
            }
            if ((data[i] != '0' && data[i] != '1') || ++length > 131089) return 1;
            run = data[i] == '1' ? run + 1 : 0;
            if (run > best) best = run;
        }
    }
    if (!ended || !length) return 1;
    std::printf("%u\n", best);
}
