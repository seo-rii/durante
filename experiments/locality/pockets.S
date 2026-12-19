/* Two eight-byte records in each 64-byte line. All treatments initialize
 * the same words in ascending order before selecting a walk and latch. */
.set lines, 1 << 18
.set mask, lines - 1
.set visits, (1 << 20) + 23117

.bss
.balign 4096
table: .skip lines * 64
result: .skip 8
params: .skip 4

.section .rodata
.balign 8
walks: .quad register_latch, stack_latch
active: .long 64, 256, 1024, 4096, 16384, 262144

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
    sub $48, %eax
    cmp $5, %eax
    ja invalid
    movzbl 1(%rsi), %r8d
    sub $48, %r8d
    cmp $1, %r8d
    ja invalid
    movzbl 2(%rsi), %r9d
    sub $48, %r9d
    cmp $1, %r9d
    ja invalid
    lea active(%rip), %rdx
    mov (%rdx,%rax,4), %r10d
    dec %r10d
    lea table(%rip), %rdi
    xor %r11d, %r11d

generate:
    /* The nearby record contains the next line's index in units of
     * eight bytes. Entry j contributes j + 1 on either walk. */
    lea 1(%r11), %ecx
    mov %ecx, 4(%rdi)
    and %r10d, %ecx
    shl $3, %ecx
    mov %ecx, (%rdi)

    /* Recover j for physical line P(j). The two odd multipliers are
     * modular inverses. A shift by half the bit width inverts itself. */
    imul $215753, %r11d, %eax
    and $mask, %eax
    mov %eax, %ecx
    shr $9, %ecx
    xor %ecx, %eax
    imul $171109, %eax, %eax
    and $mask, %eax
    inc %eax
    mov %eax, 12(%rdi)

    /* Store 8 * P((j + 1) mod active) as the scattered successor. */
    and %r10d, %eax
    imul $0xb56d, %eax, %eax
    and $mask, %eax
    mov %eax, %ecx
    shr $9, %ecx
    xor %ecx, %eax
    imul $61305, %eax, %eax
    and $mask, %eax
    shl $3, %eax
    mov %eax, 8(%rdi)
    add $64, %rdi
    inc %r11d
    cmp $lines, %r11d
    jb generate

begin:
    lea table(%rip), %rsi
    lea (%rsi,%r8,8), %rsi
    xor %edx, %edx
    xor %edi, %edi
    xor %ebx, %ebx
    mov $visits, %ebp
    push %rbp
    lea walks(%rip), %rax
    jmp *(%rax,%r9,8)

.macro walk name, limit
    .p2align 7
\name:
    cmp $lines * 8, %edi
    jae invalid
    add 4(%rsi,%rdi,8), %ebx
    mov (%rsi,%rdi,8), %edi
    inc %edx
    cmp \limit, %edx
    jne \name
    jmp finish
.endm
walk register_latch, %ebp
walk stack_latch, (%rsp)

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
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
