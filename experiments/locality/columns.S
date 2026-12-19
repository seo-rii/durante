/* A single inner loop per unroll factor. Interchange the inner
 * and outer steps to change direction without changing its code. */
.set reads, 1 << 24
.section .rodata
entries: .quad scalar_turn, unrolled_turn
widths: .long 128, 256, 512

.bss
params: .skip 5
result: .skip 8
.balign 4096
table: .skip 512 * 513 * 4

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    movzbl (%rsi), %eax
    cmp $2, %eax
    ja invalid
    testl $0xfefefe00, (%rsi)
    jnz invalid
    mov widths(,%rax,4), %r8d
    movzbl 1(%rsi), %r9d
    add %r8d, %r9d
    shl $2, %r9d
    movzbl 2(%rsi), %r12d
    movzbl 3(%rsi), %r15d
    mov %r8d, %ecx
    imul %ecx, %ecx
    mov $reads, %eax
    xor %edx, %edx
    div %ecx
    mov %eax, %r10d
    mov %r8d, %ebx
    lea table(%rip), %r11

fill_row:
    mov %r8d, %ecx
    mov %r11, %rdi
fill:
    /* Division leaves zero in edx. Assign 1 through N squared
     * in logical row order. Padding retains its initial zero. */
    inc %edx
    mov %edx, (%rdi)
    add $4, %rdi
    dec %ecx
    jne fill
    add %r9, %r11
    dec %ebx
    jne fill_row

dispatch:
    mov $4, %esi
    mov %r9d, %edx
    test %r12d, %r12d
    cmovne %esi, %r9d
    cmovne %edx, %esi
    lea (%rsi,%rsi,2), %rbp
    xor %eax, %eax
    xor %ebx, %ebx
    xor %r13d, %r13d
    xor %r14d, %r14d
    jmp *entries(,%r15,8)

.macro sweep mode, lanes
\mode\()_turn:
    lea table(%rip), %r11
    mov %r8d, %r12d
\mode\()_line:
    mov %r11, %rdi
    mov %r8d, %ecx
    jmp \mode

    .p2align 6
\mode:
    mov (%rdi), %edx
    add %rdx, %rax
.if \lanes == 4
    mov (%rdi,%rsi), %edx
    add %rdx, %rbx
    mov (%rdi,%rsi,2), %edx
    add %rdx, %r13
    mov (%rdi,%rbp), %edx
    add %rdx, %r14
.endif
    lea (%rdi,%rsi,\lanes), %rdi
    sub $\lanes, %ecx
    jne \mode
    add %r9, %r11
    dec %r12d
    jne \mode\()_line
    dec %r10d
    jne \mode\()_turn
    jmp finish
.endm
sweep scalar, 1
sweep unrolled, 4

finish:
    add %rbx, %rax
    add %r13, %rax
    add %r14, %rax
    mov %rax, result(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
