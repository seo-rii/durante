/* Read a little-endian word step and mask. Each odd step visits every
 * word in the active prefix once per pass. Both loops initialize all
 * 32 MiB. Copy the low index before updating it in the measured loop. */
.global _start
.bss
.balign 4096
table: .zero 4 * (1 << 23)
io: .zero 8
.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea io(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne invalid
    mov io(%rip), %r15d
    mov io+4(%rip), %r14d
    and $((1 << 23) - 1), %r14d
    lea table(%rip), %rdi
    xor %eax, %eax
init:
    mov %eax, (%rdi,%rax,4)
    inc %eax
    cmp $(1 << 23), %eax
    jne init
    xor %edx, %edx
    xor %esi, %esi
    mov $(2 << 23), %ecx
stream:
    mov %edx, %r8d
    add %r15d, %edx
    and %r14d, %edx
#if STORE
    mov %ecx, (%rdi,%r8,4)
#else
    add (%rdi,%r8,4), %esi
#endif
    dec %ecx
    jne stream
    mov 4(%rdi), %eax
    mov %eax, io(%rip)
    mov %esi, io+4(%rip)
    mov $1, %eax
    mov $1, %edi
    lea io(%rip), %rsi
    mov $8, %edx
    syscall
    mov $60, %eax
    xor %edi, %edi
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
