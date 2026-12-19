#include <ctype.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t queens(uint32_t board, uint32_t columns, uint32_t left, uint32_t right) {
    if (columns == board)
        return 1;
    uint32_t available = board & ~(columns | left | right);
    uint32_t total = 0;
    while (available) {
        uint32_t bit = available & -available;
        available ^= bit;
        total += queens(board, columns | bit, (left | bit) << 1, (right | bit) >> 1);
    }
    return total;
}

static uint32_t prime_count(uint32_t n) {
    uint8_t *prime = malloc(n + 1);
    if (!prime)
        exit(EXIT_FAILURE);
    memset(prime, 1, n + 1);
    prime[0] = prime[1] = 0;
    for (uint32_t p = 2; p * p <= n; ++p)
        if (prime[p])
            for (uint32_t k = p * p; k <= n; k += p)
                prime[k] = 0;
    uint32_t total = 0;
    for (uint32_t i = 0; i <= n; ++i)
        total += prime[i] == 1;
    free(prime);
    return total;
}

int main(void) {
    const int limits[] = {15, 64000000};
    int mode, size;
    char separator, extra;
    if (scanf("%9d%c%9d %c", &mode, &separator, &size, &extra) != 3 ||
        !isspace((unsigned char)separator) || mode < 0 || mode > 1 ||
        size < 1 || size > limits[mode])
        return 1;
    uint32_t n = (uint32_t)size;
    uint32_t result = mode == 0 ? queens((1u << n) - 1, 0, 0, 0) : prime_count(n);
    printf("%" PRIu32 "\n", result);
    return 0;
}
