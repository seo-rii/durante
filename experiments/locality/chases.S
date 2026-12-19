/* One word per 64-byte line. Every lane follows the same ring.
 * Three ASCII digits select ring size, total visits and active lanes. */
.bss
.balign 4096
table: .skip 1 << 24
seeds: .skip 8 * 4
result: .skip 16
.set result_size, . - result
params: .skip 4

.section .rodata
.balign 8
walks: .quad walk1, walk2, walk4, walk8
nodes: .long 512, 4096, 32768, 262144
groups: .long 32768, 98304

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
    movzwl (%rsi), %eax
    xor $0x3030, %eax
    test $0xfefc, %eax
    jnz invalid
    movzbl 2(%rsi), %edx
    sub $48, %edx
    cmp $3, %edx
    ja invalid
    movzbl %ah, %ecx
    mov groups(,%rcx,4), %ecx
    movzbl %al, %eax
    mov nodes(,%rax,4), %ebx
    lea -1(%rbx), %r10d
    mov %ebx, %r11d
    shr $3, %r11d
    dec %r11d
    lea table(%rip), %rdi
    xor %r8d, %r8d
    mov $8, %r9d

generate:
    /* Visit i in reverse order. P(n) = P(0) = 0 closes the ring. */
    dec %ebx
    imul $0x4453, %ebx, %eax
    and %r10d, %eax
    mov %eax, %esi
    shr $5, %esi
    xor %esi, %eax
    imul $0x345b, %eax, %eax
    and %r10d, %eax
    shl $6, %eax
    mov %r8d, (%rdi,%rax)
    mov %eax, %r8d
    test %r11d, %ebx
    jnz next
seed:
    dec %r9d
    mov %eax, seeds(,%r9,4)
next:
    test %ebx, %ebx
    jnz generate

begin:
    /* Bit reversal leaves every power-of-two prefix evenly spaced. */
    mov seeds(%rip), %r8d
    mov seeds+16(%rip), %r9d
    mov seeds+8(%rip), %r10d
    mov seeds+24(%rip), %r11d
    mov seeds+4(%rip), %r12d
    mov seeds+20(%rip), %r13d
    mov seeds+12(%rip), %r14d
    mov seeds+28(%rip), %r15d
    xor %eax, %eax
    xor %ebx, %ebx
    mov walks(,%rdx,8), %rbp
    xor %edx, %edx
    xor %esi, %esi
    jmp *%rbp

.macro hop reg, sum
    mov (%rdi,%r\reg), %r\reg\()d
    add %r\reg, %\sum
.endm

.macro walk width, a,b,c,d,e,f,g,h
    .p2align 7
walk\width:
    hop \a, rax
    hop \b, rbx
    hop \c, rdx
    hop \d, rsi
    hop \e, rax
    hop \f, rbx
    hop \g, rdx
    hop \h, rsi
    dec %ecx
    jne walk\width
    jmp finish
.endm

walk 1, 8,8,8,8,8,8,8,8
walk 2, 8,9,8,9,8,9,8,9
walk 4, 8,9,10,11,8,9,10,11
walk 8, 8,9,10,11,12,13,14,15

finish:
    add %rbx, %rax
    add %rdx, %rax
    add %rsi, %rax
    mov %rax, result(%rip)
    add %r9, %r8
    add %r10, %r8
    add %r11, %r8
    add %r12, %r8
    add %r13, %r8
    add %r14, %r8
    add %r15, %r8
    mov %r8, result+8(%rip)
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
