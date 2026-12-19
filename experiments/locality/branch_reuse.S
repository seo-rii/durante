/* The same TEST visits table[i & mask] in every pass. Each byte is 1
 * or 2. Changing just the packed two-bit selectors changes the decisions
 * without changing the byte table, its access order or the instruction path
 * leading up to the branch. Each arm adds the one-based visit number. */
.global _start
.bss
.p2align 12
input:     .skip 4096
table:     .skip CAPACITY
selectors: .skip ROWS / 4
output:    .skip 16
.set size, output - input

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov input(%rip), %r13d
    cmp $CAPACITY, %r13d
    jae error
    lea table(%rip), %r12
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    mov $1, %r11d
pass:
    xor %esi, %esi
    lea selectors(%rip), %rdi
    mov $(ROWS / 32), %ebx
    jmp word
.p2align 5
word:
    mov (%rdi), %rdx
    add $8, %rdi
    mov $32, %ecx
    jmp head
.p2align 6
head:
    testb %dl, (%r12,%rsi)
    jnz one
    add %r11, %r9
    jmp tail
one:
    add %r11, %r10
    jmp tail
    ud2
tail:
    shr $2, %rdx
    inc %esi
    and %r13d, %esi
    inc %r11
    dec %ecx
    jnz head
    dec %ebx
    jnz word
    dec %r8d
    jnz pass
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
