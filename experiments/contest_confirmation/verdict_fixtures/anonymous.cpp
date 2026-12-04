#include <chrono>
#include <cstddef>
#include <sys/mman.h>
#include <thread>

int main() {
    constexpr std::size_t bytes = 96 * 1024 * 1024;
    void* mapping = mmap(nullptr, bytes, PROT_READ | PROT_WRITE,
                         MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mapping == MAP_FAILED) {
        return 2;
    }
    auto* memory = static_cast<volatile unsigned char*>(mapping);
    for (std::size_t offset = 0; offset < bytes; offset += 4096) {
        memory[offset] = 1;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(250));
    const bool resident = memory[bytes - 4096] == 1;
    munmap(mapping, bytes);
    return resident ? 0 : 1;
}
