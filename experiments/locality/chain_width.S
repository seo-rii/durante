/* Keep the allocation and initialization of every u32 entry fixed.
 * The input mask sets the cycle length. Only the NOP count varies. */
.global _start
.bss
.p2align 12
table: .skip WORDS * 4
data:  .skip 4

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
    cmp $WORDS, %edx
    jne init
    xor %r8d, %r8d
    mov $VISITS, %ecx
walk:
    mov (%rdi,%r8,4), %r8d
    .rept WIDTH - 3
    nop
    .endr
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
