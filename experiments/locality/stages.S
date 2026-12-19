/* Interleave 1, 2, 4 or 8 prefix maxima. Only the initial indices
 * change with the recurrence distance and the order of the loads. */
.set words, 512
.set passes, (1 << 22) / words
.set first, 8
.set candidates, first + words + 8

.section .rodata
entries: .quad narrow_init, wide_init

.bss
params: .skip 4
.balign 4096
table: .skip (candidates + words) * 8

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
    testl $0xfffefefc, (%rsi)
    jnz invalid

    movzbl (%rsi), %ecx
    mov $1, %eax
    shl %cl, %eax
    mov $first, %r8d
    sub %eax, %r8d
    mov $candidates, %r9d
    mov %r8d, %edx
    cmpb $0, 2(%rsi)
    cmovne %r9d, %r8d
    cmovne %edx, %r9d
    movzbl 1(%rsi), %r15d
    mov $passes, %r10d
    lea table(%rip), %rdi
    jmp *entries(,%r15,8)

.macro scan name, width, left, right, scale
\name\()_init:
    movabs $\scale, %rbp
    xor %ecx, %ecx
\name\()_fill:
    mov %ecx, %eax
    xor $15, %eax
    imul %rbp, %rax
    mov \left, candidates*\width(%rdi,%rcx,\width)
    inc %ecx
    cmp $words, %ecx
    jne \name\()_fill

\name\()_turn:
    mov %r8d, %esi
    mov %r9d, %edx
    mov $first, %ecx
    jmp \name

    .p2align 6
\name:
    mov (%rdi,%rsi,\width), \left
    mov (%rdi,%rdx,\width), \right
    cmp \right, \left
    cmovb \right, \left
    mov \left, (%rdi,%rcx,\width)
    inc %esi
    inc %edx
    inc %ecx
    cmp $first+words, %ecx
    jne \name
    dec %r10d
    jne \name\()_turn

    lea first*\width(%rdi), %rsi
    mov $words*\width, %edx
    jmp finish
.endm
scan narrow, 4, %eax, %ebx, 0x800001
scan wide, 8, %rax, %rbx, 0x80000000000001

finish:
    mov $1, %eax
    mov $1, %edi
    syscall
    cmp %edx, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
