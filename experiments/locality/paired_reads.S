/* Input: two signed byte steps in [-16, 16] and a separate-output flag.
 * Start negative traversals at the high end of their active span. */
.global _start
.bss
.p2align 12
left:   .skip 16 * ROWS
        .skip 64
right:  .skip 16 * ROWS
        .skip 64
result: .skip 16 * ROWS
args:   .skip 12

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea args(%rip), %rsi
    mov $12, %edx
    syscall
    cmp $12, %eax
    jne error
    movslq (%rsi), %r8
    movslq 4(%rsi), %r9
    mov 8(%rsi), %r10d
    lea 16(%r8), %eax
    cmp $32, %eax
    ja error
    lea 16(%r9), %eax
    cmp $32, %eax
    ja error
    cmp $1, %r10d
    ja error
    imul $(result-left), %r10d, %r10d
    xor %ecx, %ecx
    jmp fill

/* Touch all three buffers for every case. Offset each by a cache
 * line relative to the preceding one to avoid identical page offsets. */
.p2align 5
fill:
    lea 1(%rcx), %eax
    mov %eax, left(,%rcx,4)
    lea 7(%rcx,%rcx,2), %eax
    mov %eax, right(,%rcx,4)
    movl $0, result(,%rcx,4)
    inc %ecx
    cmp $(4 * ROWS), %ecx
    jne fill
    lea left(%rip), %r12
    lea right(%rip), %r13
    xor %ebx, %ebx
    imul $(1 - ROWS), %r8, %rax
    test %rax, %rax
    cmovl %rbx, %rax
    add %rax, %r12
    imul $(1 - ROWS), %r9, %rax
    test %rax, %rax
    cmovl %rbx, %rax
    add %rax, %r13
    mov $ROUNDS, %ebp
    jmp pass

pass:
    mov %r12, %rdi
    mov %r13, %rsi
    mov $ROWS, %ecx
    jmp pair
.p2align 5
pair:
    mov (%rdi), %eax
    mov (%rsi), %edx
    add %edx, %eax
    mov %eax, (%rdi,%r10)
    add %r8, %rdi
    add %r9, %rsi
    dec %ecx
    jne pair
    dec %ebp
    jne pass

    mov $1, %eax
    mov $1, %edi
    lea left(%rip), %rsi
    mov $(args-left), %edx
    syscall
    cmp $(args-left), %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
