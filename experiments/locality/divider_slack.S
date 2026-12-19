/* Both variants divide the same two progressions on every visit.
 * The second dividend uses either the just-computed quotient (RAX)
 * or its independently advanced copy (RCX). Neither feeds the next
 * visit. All four divide results and four ADD lanes reach stdout. */
.text
.globl _start
_start:
    mov $DA, %ebx
    mov $DB, %ebp
    mov $(QA - 1), %ecx
    movabs $(FIRST_A - DA - 1), %rsi
    movabs $(FIRST_B - QA - DB), %rdi
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    xor %r12d, %r12d
    xor %r13d, %r13d
    xor %r14d, %r14d
    xor %r15d, %r15d
    jmp step
.p2align 6
step:
    add $(DA + 1), %rsi
    add $DB, %rdi
    inc %rcx
    jmp body
.p2align 6
body:
    mov %rsi, %rax
    xor %edx, %edx
    divq %rbx
    add %rax, %r8
    add %rdx, %r9
    lea (%rdi,INDEX), %rax
    xor %edx, %edx
    divq %rbp
    add %rax, %r10
    add %rdx, %r11
    .rept GROUPS
    add $3, %r12
    add $5, %r13
    add $7, %r14
    add $11, %r15
    .endr
    cmp $(QA + TRIPS - 1), %ecx
    jne step
    push %r15
    push %r14
    push %r13
    push %r12
    push %r11
    push %r10
    push %r9
    push %r8
    mov $1, %eax
    mov $1, %edi
    mov %rsp, %rsi
    mov $64, %edx
    syscall
    cmp $64, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
