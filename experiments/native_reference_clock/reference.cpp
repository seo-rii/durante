// Fixed arithmetic throughput reference. Every transition depends on its predecessor.
#include <cstdint>
#include <iostream>
int main() {
    std::uint64_t state = 37;
    for (int i = 0; i < 16000000; ++i) {
        state = state * UINT64_C(6364136223846793005) + UINT64_C(1442695040888963407);
        // Preserve each transition with no generated barrier instructions.
        asm volatile ("" : "+r" (state));
    }
    std::cout << state << '\n';
}
