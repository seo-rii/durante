/* All forms traverse the same masked permutation at one load per iteration.
 * Keep five instructions in the hot loop. FORM=4 is a negative control
 * which overwrites the value and reads element zero on every iteration. */
.global _start
.bss
.balign 4096
table: .zero 4 * (1 << 24)
data: .zero 4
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
 mov %eax, (%rdi,%rdx,4)
 inc %edx
 cmp $(1 << 24), %edx
 jne init
 xor %r8d, %r8d
 mov $((1 << 21) + 1), %ecx
walk:
#if FORM == 0
 mov (%rdi,%r8,4), %r8d
 nop
 nop
#elif FORM == 1
 mov (%rdi,%r8,4), %r8d
 and %r15d, %r8d
 nop
#elif FORM == 2
 mov (%rdi,%r8,4), %r9d
 nop
 mov %r9d, %r8d
#elif FORM == 3
 mov (%rdi,%r8,4), %r9d
 and %r15d, %r9d
 mov %r9d, %r8d
#elif FORM == 4
 mov (%rdi,%r8,4), %r9d
 and %r15d, %r9d
 mov $0, %r8d
#else
#error Unknown form
#endif
 dec %ecx
 jnz walk
 mov %r8d, data(%rip)
 mov $1, %eax
 mov $1, %edi
 lea data(%rip), %rsi
 mov $4, %edx
 syscall
 mov $60, %eax
 xor %edi, %edi
 syscall
invalid:
 mov $60, %eax
 mov $1, %edi
 syscall
.section .note.GNU-stack,"",@progbits
