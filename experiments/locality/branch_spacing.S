/* Split the sum of visit numbers by sign. Nonzero bytes pass the
 * first test. The next block consists only of JG using those flags.
 * The negative arm starts two bytes later and ends in its own JB. */
.global _start
.bss
.p2align 12
input: .skip ROWS

.macro arm accumulator
    inc %r11
    add %r11, \accumulator
    inc %rsi
    cmp %rdi, %rsi
    jb head
    jmp next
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
    lea ROWS(%rsi), %rdi
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
pass:
    lea input(%rip), %rsi
    jmp head

.p2align 6
    .fill 3 + SHIFT, 1, 0xcc
head:
    cmpb $0, (%rsi)
    je error
sign:
    jg positive
negative:
    arm %r9
positive:
    arm %r10
.p2align 6
next:
    dec %r8d
    jnz pass

    mov %r9, input(%rip)
    mov %r10, input+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea input(%rip), %rsi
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
