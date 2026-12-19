/* Split a byte sum by two flags. Both tests run once per visit.
 * Duplicating the counter and back edge on the last two arms keeps
 * each visit at four blocks, including across input wraparound. */
.global _start
.bss
.p2align 12
input:  .skip ROWS
output: .skip 32

.macro finish accumulator
    add %rax, \accumulator
    inc %rsi
    cmp %rdi, %rsi
    cmove %rdx, %rsi
    dec %ecx
    jnz first
    jmp done
    ud2
.endm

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
    finish %r10
second_set:
    finish %r11
done:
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
