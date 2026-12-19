/* Same link, base and exit test on both paths. Only the checked
 * inner loop tests the incoming index against the table bound. */
.set lines, 1 << 18
.set steps, 1 << 20

.section .rodata
entries: .quad plain_round, checked_round
active: .long 64, 512, 4096, 16384, 65536, 262144
coefficients: .long 1, 1, 1664525, 1013904223

.bss
params: .skip 4
result: .skip 8
.balign 4096
table: .skip lines * 64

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
    movzbl (%rsi), %eax
    cmp $5, %eax
    ja invalid
    movzwl 1(%rsi), %edx
    test $0xfefe, %edx
    jnz invalid
    movzbl 1(%rsi), %r8d
    movzbl 2(%rsi), %r9d
    mov coefficients(,%r8,8), %r12d
    mov coefficients+4(,%r8,8), %r13d
    mov active(,%rax,4), %r10d
    mov $steps, %eax
    xor %edx, %edx
    div %r10d
    mov %eax, %ecx
    lea (,%r10,8), %r11d
    lea -1(%r11), %r14d
    dec %r10d
    lea table(%rip), %rsi
    xor %edi, %edi

fill:
    /* The division leaves remainder zero in edx. Store one link
     * per line in ascending address order for every treatment. */
    mov %edx, %eax
    imul %r12d, %eax
    add %r13d, %eax
    and %r10d, %eax
    shl $3, %eax
    mov %eax, (%rsi,%rdi,8)
    add $8, %edi
    inc %edx
    cmp $lines, %edx
    jb fill

begin:
    xor %edi, %edi
    xor %ebx, %ebx
    jmp *entries(,%r9,8)

.macro walk mode, guard
\mode\()_round:
    /* Mix the first successor into the result. The other links
     * must bring us back to the starting record exactly once. */
    mov %edi, %edx
    mov (%rsi,%rdi,8), %edi
    imul $33, %ebx, %ebx
    add %edi, %ebx
    jmp \mode

    .p2align 6
\mode:
.if \guard
    cmp %r11d, %edi
    jae invalid
.endif
    mov (%rsi,%rdi,8), %edi
    cmp %edx, %edi
    jne \mode

    /* Rotate to the next physical line after each complete tour. */
    xor %edi, %ebx
    add $8, %edi
    and %r14d, %edi
    dec %ecx
    jnz \mode\()_round
    jmp finish
.endm
walk plain, 0
walk checked, 1

finish:
    mov %edi, result(%rip)
    mov %ebx, result+4(%rip)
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
