#include <stdint.h>
#include <stdio.h>
int main(void) {
    volatile uint32_t a[1024] = {0};
    uint32_t x = 17;
    for (int i=0; i<30000; i++) {
        x = x * 1664525u + 1013904223u;
        a[x % 1024] += (x & 7u) + 3u;
    }
    uint32_t sum = 0;
    for (int i=0; i<1024; i++) sum += a[i];
    printf("%u\n", sum);
}
