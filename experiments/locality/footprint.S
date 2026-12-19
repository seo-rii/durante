/* Matched-work control. Fill the same 64 MiB on every invocation.
 * The input mask changes only the active cycle of the second loop.
 * The multiplier is 1 mod 64 and the increment is 33 mod 64. */
#ifndef CHAINS
#error Specify one, two or four chains
#endif
.global _start
.bss
.balign 4096
table: .zero 8 * (1 << 23)
data: .zero 16
.text
_start:
 xor %eax, %eax
 xor %edi, %edi
 lea data(%rip), %rsi
 mov $4, %edx
 syscall
 cmp $4, %eax
 jne invalid
 mov data(%rip), %r15d
 lea table(%rip), %rdi
 xor %edx, %edx
init:
 imul $0x9e3779c1, %edx, %eax
 add $0x6a09e621, %eax
 and %r15d, %eax
 mov %rax, (%rdi,%rdx,8)
 inc %edx
 cmp $(1 << 23), %edx
 jne init
 xor %r8d, %r8d
 mov $1, %r9d
 mov $2, %r10d
 mov $3, %r11d
 mov $(1 << 20), %ecx
walk:
 mov (%rdi,%r8,8), %r8
#if CHAINS == 1
 mov (%rdi,%r8,8), %r8
 mov (%rdi,%r8,8), %r8
 mov (%rdi,%r8,8), %r8
#elif CHAINS == 2
 mov (%rdi,%r9,8), %r9
 mov (%rdi,%r8,8), %r8
 mov (%rdi,%r9,8), %r9
#elif CHAINS == 4
 mov (%rdi,%r9,8), %r9
 mov (%rdi,%r10,8), %r10
 mov (%rdi,%r11,8), %r11
#else
#error Invalid chain count
#endif
 dec %ecx
 jnz walk
 mov %r8d, data(%rip)
 mov %r9d, data+4(%rip)
 mov %r10d, data+8(%rip)
 mov %r11d, data+12(%rip)
 mov $1, %eax
 mov $1, %edi
 lea data(%rip), %rsi
 mov $16, %edx
 syscall
 mov $60, %eax
 xor %edi, %edi
 syscall
invalid:
 mov $60, %eax
 mov $1, %edi
 syscall
.section .note.GNU-stack,"",@progbits
