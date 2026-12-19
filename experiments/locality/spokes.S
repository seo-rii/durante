/* Follow full-width pointers. The linker places table above UINT32_MAX.
 * The three input digits select the extent, lane count and unroll. */
.bss
.balign 4096
table: .skip 1 << 24

.data
.balign 8
result: .skip 24
.set result_size, . - result
params: .skip 4

.section .rodata
.balign 8
walks: .quad one3, one6, one12, one24, three3, three6, three12, three24
rounds: .long 786456/3, 786456/6, 786456/12, 786456/24
nodes: .long 4096, 32768, 262144
thirds: .long 4096/3, 32768/3, 262144/3

/* P(i) is a permutation for a power-of-two number of lines. */
.macro address
    imul $0xb56d, %eax, %eax
    and %r11d, %eax
    mov %eax, %esi
    shr $7, %esi
    xor %esi, %eax
    imul $0x594d, %eax, %eax
    and %r11d, %eax
    shl $6, %eax
    add %rdi, %rax
.endm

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
    cmp $2, %eax
    ja invalid
    movzbl 1(%rsi), %edx
    sub $48, %edx
    cmp $1, %edx
    ja invalid
    movzbl 2(%rsi), %ecx
    sub $48, %ecx
    cmp $3, %ecx
    ja invalid
    lea walks(%rip), %rbp
    mov rounds-walks(%rbp,%rcx,4), %r12d
    lea (%rcx,%rdx,4), %ecx
    mov nodes-walks(%rbp,%rax,4), %ebx
    mov thirds-walks(%rbp,%rax,4), %edx
    mov (%rbp,%rcx,8), %rbp
    lea -1(%rbx), %r11d
    movabs $table, %rdi
    mov %rdi, %r8

generate:
    /* Store links in reverse order, starting with the edge to P(0). */
    dec %ebx
    mov %ebx, %eax
    address
    mov %r8, (%rax)
    mov %rax, %r8
    test %ebx, %ebx
    jne generate

begin:
    /* The last generated address in r8 is P(0). */
    mov %edx, %eax
    address
    mov %rax, %r9
    lea (%rdx,%rdx), %eax
    address
    mov %rax, %r10
    jmp *%rbp

.macro loops count
    .p2align 7
one\count:
    .rept \count
    mov (%r8), %r8
    .endr
    dec %r12d
    jne one\count
    jmp finish

    .p2align 7
three\count:
    .rept \count / 3
    mov (%r8), %r8
    mov (%r9), %r9
    mov (%r10), %r10
    .endr
    dec %r12d
    jne three\count
    jmp finish
.endm

loops 3
loops 6
loops 12
loops 24

finish:
    sub %rdi, %r8
    sub %rdi, %r9
    sub %rdi, %r10
    mov %r8, result(%rip)
    mov %r9, result+8(%rip)
    mov %r10, result+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $result_size, %edx
    syscall
    cmp $result_size, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
