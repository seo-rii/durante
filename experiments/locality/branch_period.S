/* Partition the sum of 1-based visit numbers by bit one. Each group
 * of eight bytes has a single marker (bit two), with the last marker
 * at the end of the table. The two cold edges wrap at that marker. */
.global _start
.bss
.p2align 12
input:  .skip CAPACITY
length: .skip 4
.set bytes, . - input
output: .skip 16

.macro arm accumulator
    add %r10, \accumulator
    testb $4, (%rsi)
    lea 1(%rsi), %rsi
    jz head
    cmp %rdi, %rsi
    cmove %rdx, %rsi
    dec %ecx
    jnz head
    jmp done
    ud2
.endm

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $bytes, %edx
    syscall
    cmp $bytes, %eax
    jne error
    mov %rsi, %rdx
    mov length(%rip), %edi
    add %rsi, %rdi
    mov $(VISITS / 8), %ecx
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    jmp head

.p2align 6
head:
    inc %r10
    testb $2, (%rsi)
    jnz selected
    arm %r8
selected:
    arm %r9
done:
    mov %r8, output(%rip)
    mov %r9, output+8(%rip)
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
