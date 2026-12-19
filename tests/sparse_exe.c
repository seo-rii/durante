#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>

/* Keep the file-backed word and the BSS-only page in distant PT_LOADs. */
static volatile uint32_t marker __attribute__((section(".far_data"))) = 0x12345678;
extern volatile uint32_t page[1024];
__asm__(".pushsection .far_bss,\"aw\",@nobits\n"
        "page: .zero 4096\n"
        ".popsection");

int main(void) {
    struct rlimit limit;
    if (getrlimit(RLIMIT_AS, &limit) || limit.rlim_cur != 1ULL << 30)
        return 1;
    if ((uintptr_t)&marker != 0xc0000000ULL || (uintptr_t)page != 0x100000000ULL)
        return 2;
    if (marker != 0x12345678)
        return 3;
    for (size_t i = 0; i < 1024; ++i) {
        if (page[i] != 0)
            return 4;
    }
    page[1023] = marker;
    marker = 0;
    if (page[1023] != 0x12345678 || marker != 0)
        return 5;
    puts("sparse-exe-ok");
    return 0;
}
