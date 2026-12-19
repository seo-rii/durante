/* A four-instruction index block and a twelve-instruction update block.
 * READS changes the source of the two independent sums. DEPTH changes
 * where the old destination enters the three-add vector expression. */
.global _start
.bss
.p2align 12
words:    .skip WORDS * 4
sums:     .skip 8
.set result_size, . - words
step:     .skip 4
deltas:   .skip 12
.p2align 6
left:     .skip 4
.p2align 6
right:    .skip 4
.set size, . - words

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea words(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov step(%rip), %r9d
    movd deltas(%rip), %xmm1
    movd deltas+4(%rip), %xmm2
    movd deltas+8(%rip), %xmm3
    lea left(%rip), %rbx
    lea right(%rip), %r8
    mov (%rbx), %r12d
    mov (%r8), %r13d
    xor %eax, %eax
    xor %r14d, %r14d
    xor %r15d, %r15d
    mov $VISITS, %ecx
    jmp advance

.p2align 6
advance:
    mov %ecx, %eax
    shr $SHIFT, %eax
    and $(WORDS - 1), %eax
    js error
update:
    movd (%rsi,%rax,4), %xmm0
#if READS >= 1
    mov (%rbx), %r10d
#else
    mov %r12d, %r10d
#endif
#if READS >= 2
    mov (%r8), %r11d
#else
    mov %r13d, %r11d
#endif
#if DEPTH == 1
    movdqa %xmm1, %xmm4
    paddd %xmm2, %xmm4
    paddd %xmm3, %xmm4
    paddd %xmm0, %xmm4
#else
    movdqa %xmm0, %xmm4
    paddd %xmm1, %xmm4
    paddd %xmm2, %xmm4
    paddd %xmm3, %xmm4
#endif
    movd %xmm4, (%rsi,%rax,4)
    add %r10d, %r14d
    add %r11d, %r15d
    dec %ecx
    jne advance

    mov %r14d, sums(%rip)
    mov %r15d, sums+4(%rip)
    mov $1, %eax
    mov $1, %edi
    mov $result_size, %edx
    syscall
    cmp $result_size, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
