#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <thread>

int main() {
    if (std::getchar() == 'e') {
        std::raise(SIGFPE);
        return 1;
    }
    constexpr std::size_t page = 4096;
    constexpr std::size_t bytes = 96 * 1024 * 1024;
    void* allocation = std::aligned_alloc(page, bytes);
    if (allocation == nullptr) {
        return 2;
    }
    auto* memory = static_cast<volatile unsigned char*>(allocation);
    for (std::size_t offset = 0; offset < bytes; offset += page) {
        memory[offset] = 7;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(250));
    const bool touched = memory[bytes - page] == 7;
    std::free(allocation);
    return touched ? 0 : 3;
}
