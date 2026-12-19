/* Partition the sum of a byte array independently by two flag bits.
 * Every byte takes five blocks. Wrapping the pointer uses no branch,
 * so repeated paths continue across the end of the input. */
.global _start
.bss
.p2align 12
input:  .skip ROWS
output: .skip 32

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $ROWS, %edx
    syscall
    cmp $ROWS, %eax
    jne error
    mov %rsi, %rdx
    lea output(%rip), %rdi
    mov $VISITS, %ecx
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    jmp first
.p2align 6
first:
    movzbl (%rsi), %eax
    testb $2, %al
    jnz first_set
    add %rax, %r8
    jmp second
first_set:
    add %rax, %r9
    jmp second
    ud2
second:
    testb $4, %al
    jnz second_set
    add %rax, %r10
    jmp latch
second_set:
    add %rax, %r11
    jmp latch
    ud2
latch:
    inc %rsi
    cmp %rdi, %rsi
    cmove %rdx, %rsi
    dec %ecx
    jnz first
    mov %r8, output(%rip)
    mov %r9, output+8(%rip)
    mov %r10, output+16(%rip)
    mov %r11, output+24(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $32, %edx
    syscall
    cmp $32, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
