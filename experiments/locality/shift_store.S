/* Four integer generators. Each stores one word per iteration. Input
 * contains the kernel ID and the ring mask (in 32-bit words). */
.global _start
.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea output(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne error
    mov (%rsi), %r10d
    cmp $3, %r10d
    ja error
    mov 4(%rsi), %r8d
    cmp $VISITS, %r8d
    jae error
    lea words(%rip), %rdi
    xor %esi, %esi
    jmp prime

/* Fault in the same writable pages, including the guard page, even
 * when the kernel overwrites just one word. */
prime:
    movl $0, (%rdi,%rsi)
    add $4096, %esi
    jmp check
check:
    cmp $(4 * VISITS), %esi
    jbe prime
    movl $0x13579bdf, 4(%rdi,%r8,4)
    xor %esi, %esi
    mov $0x23456789, %eax
    mov $0x5e13ca74, %ebx
    mov $0xd90b62f3, %edx
    mov $VISITS, %r9d
    jmp *entries(,%r10,8)

/* A doubling by ADD has exactly the same u32 result as SHL by one.
 * Substituting it keeps the work at 26 instructions without padding. */
.macro mix state, distance, heavy
    mov \state, %ecx
.if \heavy
    shl $1, %ecx
.else
    add %ecx, %ecx
.endif
    xor %ecx, \state
    mov \state, %ecx
    shr $\distance, %ecx
    xor %ecx, \state
.endm

.macro kernel name, second, third, heavy
.p2align 6
\name:
    mix %eax, 3, \heavy
    mix \second, 7, \heavy
    mix \third, 13, \heavy
    mov %eax, %ecx
    xor %ebx, %ecx
    xor %edx, %ecx
    mov %ecx, (%rdi,%rsi,4)
    inc %esi
    and %r8d, %esi
    dec %r9d
    jne \name
    jmp done
.endm

kernel serial6, %eax, %eax, 1
kernel serial3, %eax, %eax, 0
kernel parallel6, %ebx, %edx, 1
kernel parallel3, %ebx, %edx, 0

/* Final register states, first/middle/last words and the first word
 * beyond the active span. Neither the generator nor its loop reads RAM. */
done:
    mov %eax, output(%rip)
    mov %ebx, output+4(%rip)
    mov %edx, output+8(%rip)
    mov (%rdi), %eax
    mov %eax, output+12(%rip)
    mov %r8d, %esi
    shr $1, %esi
    mov (%rdi,%rsi,4), %eax
    mov %eax, output+16(%rip)
    mov (%rdi,%r8,4), %eax
    mov %eax, output+20(%rip)
    mov 4(%rdi,%r8,4), %eax
    mov %eax, output+24(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $28, %edx
    syscall
    cmp $28, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall

.section .rodata
entries:
    .quad serial6, serial3, parallel6, parallel3
.bss
.p2align 12
words: .skip 4 * (VISITS + 1)
output: .skip 28
.section .note.GNU-stack,"",@progbits
