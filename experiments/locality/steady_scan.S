/* The regular input file holds signed words at STRIDE byte intervals.
 * The two paths have distinct back edges but identical work. Save
 * the last word of every group in the accumulator for its sign. */
.global _start
.bss
.p2align 12
input:  .skip ROWS * STRIDE
output: .skip 16

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $(ROWS * STRIDE), %edx
    syscall
    cmp $(ROWS * STRIDE), %eax
    jne error
    xor %r12d, %r12d
    xor %r13d, %r13d
    mov $ROUNDS, %r10d
pass:
    lea input(%rip), %rsi
    lea (GROUP * STRIDE)(%rsi), %rcx
    mov $(ROWS / GROUP), %r8d
    jmp head
.p2align 6
head:
    mov (%rsi), %eax
    cmp $0, %eax
    jl negative
    add $STRIDE, %rsi
    cmp %rcx, %rsi
    jb head
    add %rax, %r12
    jmp next
negative:
    add $STRIDE, %rsi
    cmp %rcx, %rsi
    jb head
    add %rax, %r13
    jmp next
next:
    add $(GROUP * STRIDE), %rcx
    dec %r8d
    jnz head
    dec %r10d
    jnz pass

    mov %r12, output(%rip)
    mov %r13, output+8(%rip)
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
