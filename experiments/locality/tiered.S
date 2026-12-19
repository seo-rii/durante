/* Ascend a heap-ordered tree. The destination index is either the
 * parent itself or its counterpart in a disjoint output buffer. */
.section .rodata
entries: .quad plain_pass, checked_pass
sizes: .long 512,4864, 32768,43, 1048576,1

.bss
params: .skip 4
.balign 8
result: .skip 20 * 8
.balign 4096
table: .skip (1048576 + 8 + 524288) * 8

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $3, %eax
    jne invalid
    movzbl (%rsi), %ecx
    cmp $2, %ecx
    ja invalid
    testl $0xfffefe00, (%rsi)
    jnz invalid
    mov sizes(,%rcx,8), %r8d
    mov sizes+4(,%rcx,8), %r10d
    lea 8(%r8), %r9d
    xor %eax, %eax
    cmpb $0, 1(%rsi)
    cmove %eax, %r9d
    movzbl 2(%rsi), %r15d
    lea table(%rip), %rdi
    mov %r8d, %ecx
    mov $1, %eax

fill:
    /* Node i starts with N - i. Index zero is unused. */
    mov %rax, -8(%rdi,%rcx,8)
    inc %eax
    dec %ecx
    jne fill

dispatch:
    shr %r8d
    mov %r8d, %r11d
    shr %r11d
    xor %r12d, %r12d
    jmp *entries(,%r15,8)

.macro ascend mode
\mode\()_pass:
    mov %r11d, %r13d
\mode\()_path:
    mov %r13d, %ecx
    jmp \mode

    .p2align 6
\mode:
    cmp %r8d, %ecx
.ifc \mode,checked
    jae invalid
.else
    test %ecx, %ecx
.endif
\mode\()_body:
    lea (%rcx,%rcx), %edx
    lea (%rcx,%r9), %r14d
    mov (%rdi,%rdx,8), %rax
    mov 8(%rdi,%rdx,8), %rbx
    cmp %rbx, %rax
    cmova %rbx, %rax
    mov %rax, (%rdi,%r14,8)
    shr %ecx
    jne \mode
    add %rax, %r12
    add $2, %r13d
    cmp %r8d, %r13d
    jb \mode\()_path
    dec %r10d
    jne \mode\()_pass
    jmp report
.endm
ascend plain
ascend checked

invalid:
    mov $1, %edi
    mov $60, %eax
    syscall

report:
    /* Root sum across all paths, then one parent per level along
     * the left edge of the final output, from the bottom upwards. */
    lea (%rdi,%r9,8), %rsi
    lea result(%rip), %rdi
    mov %r12, (%rdi)
    mov %r11d, %ecx
collect:
    mov (%rsi,%rcx,8), %rax
    mov %rax, 8(%rdi)
    add $8, %rdi
    shr %ecx
    jne collect
finish:
    lea result(%rip), %rsi
    lea 8(%rdi), %rdx
    sub %rsi, %rdx
    mov $1, %eax
    mov $1, %edi
    syscall
    cmp %edx, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
