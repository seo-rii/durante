/* Four ASCII bits select visit count, stride, clearing and update form. */
.global _start
.bss
.balign 4096
table: .skip 2048 * 1025 * 4
table_end:
result: .skip 2048 * 4
.set result_size, . - result
params: .skip 5

.section .rodata
.balign 8
counts: .long 32768, 131072
strides: .long 1, 1025
targets: .quad loop_split, loop_memory

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    xorl $0x30303030, (%rsi)
    testl $0xfefefefe, (%rsi)
    jnz invalid
    lea table(%rip), %r8
    cmpb $0, 2(%rsi)
    je dispatch
    mov %r8, %rdi
    lea table_end(%rip), %rbp
    pxor %xmm0, %xmm0
clear:
    movdqa %xmm0, (%rdi)
    movdqa %xmm0, 16(%rdi)
    movdqa %xmm0, 32(%rdi)
    movdqa %xmm0, 48(%rdi)
    add $64, %rdi
    cmp %rbp, %rdi
    jne clear
dispatch:
    movzbl (%rsi), %eax
    mov counts(,%rax,4), %edx
    movzbl 1(%rsi), %eax
    mov strides(,%rax,4), %r9d
    movzbl 3(%rsi), %eax
    mov targets(,%rax,8), %rsi
    mov $0xa2c79f65, %eax
    jmp *%rsi

/* The same xorshift32 sequence selects a logical key on both layouts. */
.macro visits form
    .p2align 6
loop_\form:
    mov %eax, %ecx
    shl $13, %ecx
    xor %ecx, %eax
    mov %eax, %ecx
    shr $17, %ecx
    xor %ecx, %eax
    mov %eax, %ecx
    shl $5, %ecx
    xor %ecx, %eax
    mov %eax, %r10d
    shr $21, %r10d
    imul %r9d, %r10d
.ifc \form,split
    mov (%r8,%r10,4), %edi
    sub $1, %edi
    mov %edi, (%r8,%r10,4)
.else
    subl $1, (%r8,%r10,4)
.endif
    sub $1, %edx
    jnz loop_\form
    jmp finish
.endm

visits split
visits memory

/* Negate each counter modulo 2^32 to recover the full histogram. */
finish:
    xor %r10d, %r10d
    xor %edi, %edi
    lea result(%rip), %rsi
readback:
    mov (%r8,%r10,4), %ecx
    neg %ecx
    mov %ecx, (%rsi,%rdi,4)
    add %r9d, %r10d
    inc %edi
    cmp $2048, %edi
    jne readback
emit:
    mov $1, %eax
    mov $1, %edi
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
