#include <chrono>
#include <cstddef>
#include <memory>
#include <thread>

int main() {
    constexpr std::size_t bytes = 96 * 1024 * 1024;
    auto allocation = std::make_unique_for_overwrite<unsigned char[]>(bytes);
    volatile unsigned char* memory = allocation.get();
    for (std::size_t offset = 0; offset < bytes; offset += 4096) {
        memory[offset] = 1;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(250));
    return memory[bytes - 4096] == 1 ? 0 : 1;
}
