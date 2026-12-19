/* A rolling LCS row. Every path updates one cell in eleven instructions. */
.set limit, 1536

.bss
.balign 4096
row: .skip 4 * limit
result: .skip 8
params: .skip 4 + 2 * limit

.section .rodata
.balign 8
updates: .quad branch, select

.text
.global _start
_start:
    /* One complete fixture fits in a single Linux pipe write. */
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $4 + 2 * limit, %edx
    syscall
    cmp $3, %eax
    jl invalid
    movzbl (%rsi), %edi
    cmp $1, %edi
    ja invalid
    movzwl 1(%rsi), %r11d
    test %r11d, %r11d
    jz invalid
    cmp $limit, %r11d
    ja invalid
    lea 3(,%r11,2), %ecx
    cmp %ecx, %eax
    jne invalid
    lea 3(%rsi), %r8
    lea (%r8,%r11), %r9
    lea row(%rip), %r10
    xor %r12d, %r12d
    xor %r13d, %r13d
    lea updates(%rip), %rdx
    jmp *(%rdx,%rdi,8)

.macro solve name
    .p2align 7
\name:
    movzbl (%r8,%r12), %edx
    xor %ecx, %ecx
    xor %ebx, %ebx
    xor %ebp, %ebp
\name\()_cell:
    /* eax holds up, ebx holds left and ebp becomes diagonal + 1. */
    mov (%r10,%rcx,4), %eax
    inc %ebp
.ifc \name,branch
    cmp (%r9,%rcx), %dl
    jne different
    mov %ebp, %ebx
    jmp store
different:
    cmp %eax, %ebx
    cmovb %eax, %ebx
store:
.else
    cmp %eax, %ebx
    cmovb %eax, %ebx
    cmp (%r9,%rcx), %dl
    cmove %ebp, %ebx
.endif
    mov %ebx, (%r10,%rcx,4)
    mov %eax, %ebp
    inc %ecx
    cmp %r11d, %ecx
    jb \name\()_cell

    /* Accumulate the answer for every nonempty prefix of word A. */
    add %ebx, %r13d
    inc %r12d
    cmp %r11d, %r12d
    jb \name
    jmp finish
.endm
solve branch
solve select

finish:
    mov %ebx, result(%rip)
    mov %r13d, result+4(%rip)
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
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
