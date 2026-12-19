/* Four input bytes select size, loop, layout and an independent tail.
 * Only the step between passes changes with the layout. */
.global _start
.bss
.balign 4096
area:   .skip 8 * (4 << 20)
params: .skip 8
result: .skip 17 * 8
.set result_size, . - result

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    testl $0xfefefefe, (%rsi)
    jnz invalid
    movzbl (%rsi), %r8d
    imul $(3 << 20), %r8d, %r8d
    add $(1 << 20), %r8d
    movzbl 2(%rsi), %r9d
    imul %r8d, %r9d
    lea area(%rip), %r10
    mov $1, %eax

pass:
    mov %r10, %rsi
    lea (%rsi,%r8), %rdi
    movq %rax, %xmm0
    punpcklqdq %xmm0, %xmm0
    cmpb $0, params+1(%rip)
    jne wide
narrow:
    mov %rax, (%rsi)
    add $8, %rsi
    cmp %rdi, %rsi
    jne narrow
    jmp next_pass
.p2align 6
wide:
    movdqa %xmm0, (%rsi)
    movdqa %xmm0, 16(%rsi)
    movdqa %xmm0, 32(%rsi)
    movdqa %xmm0, 48(%rsi)
    movdqa %xmm0, 64(%rsi)
    movdqa %xmm0, 80(%rsi)
    movdqa %xmm0, 96(%rsi)
    movdqa %xmm0, 112(%rsi)
    add $128, %rsi
    cmp %rdi, %rsi
    jne wide
next_pass:
    add %r9, %r10
    inc %eax
    cmp $9, %eax
    jne pass

    mov $1, %eax
    cmpb $0, params+3(%rip)
    je check
    mov $(1 << 23), %ecx
multiply:
    imul $1664525, %rax, %rax
    dec %ecx
    jnz multiply

/* Sample both ends of every selected buffer after all writes. */
check:
    mov %rax, result+128(%rip)
    lea area(%rip), %rsi
    lea result(%rip), %rdi
    mov $8, %ecx
readback:
    mov (%rsi), %rdx
    mov %rdx, (%rdi)
    mov -8(%rsi,%r8), %rdx
    mov %rdx, 8(%rdi)
    add %r9, %rsi
    add $16, %rdi
    dec %ecx
    jnz readback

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
