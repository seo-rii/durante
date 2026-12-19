// x86-64 SysV control. Vary only the number of dependent loads per back edge.
#include <bit>
#include <cstdint>
#include <iostream>
#include <vector>

using std::uint32_t;
using std::uint64_t;

constexpr uint32_t U = UNROLL_COUNT;
static_assert(U == 1 || U == 2 || U == 8 || U == 28);
#define STRINGIFY(x) #x
#define COUNT(x) STRINGIFY(x)

extern "C" uint32_t follow(uint64_t vertex, const uint32_t* links, uint64_t loops);

asm(".text\n"
    ".p2align 6\n"
    ".globl follow\n"
    ".type follow, @function\n"
    "follow:\n"
    "pushq %r14\n"
    "movq %rsi, %r14\n"
    "1:\n"
    ".rept " COUNT(UNROLL_COUNT) "\n"
    "movl (%r14,%rdi,4), %edi\n"
    ".endr\n"
    "decq %rdx\n"
    "jne 1b\n"
    "movl %edi, %eax\n"
    "popq %r14\n"
    "ret\n"
    ".size follow, .-follow\n");

int main() {
    static_assert(std::endian::native == std::endian::little);
    std::ios::sync_with_stdio(false);
    uint32_t header[3];
    if (!std::cin.read(reinterpret_cast<char*>(header), sizeof header)) return 1;
    const uint32_t n = header[0], start = header[1], reads = header[2];
    if (!n || n > 524288 || start >= n || !reads || reads > (1u << 24) || reads % U) return 1;

    std::vector<uint32_t> links(n);
    if (!std::cin.read(reinterpret_cast<char*>(links.data()), n * sizeof(uint32_t))) return 1;
    if (std::cin.peek() != std::char_traits<char>::eof() || std::cin.bad()) return 1;
    for (uint32_t next : links) {
        if (next >= n) return 1;
    }

    std::cout << follow(start, links.data(), reads / U) << '\n';
}
