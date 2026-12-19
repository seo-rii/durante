/* Every table entry is one. Vary only how each remainder reaches the
 * comparison, with the same three instructions after the last divide. */
.section .bss
.p2align 12
table: .skip SPAN * 4

.text
.global _start
_start:
    lea table(%rip), %r10
    mov %r10, %rdi
    mov $SPAN, %ecx
    mov $1, %eax
    rep stosl
    mov $(SPAN - 1), %r8d
    mov $1777, %ebx
    mov $ROUNDS, %ecx
    jmp top
top:
#if SECOND
    mov (%rsp), %r15
#endif
    imul $1664525, %ebx, %ebx
    add $1013904223, %ebx
    mov %ebx, %eax
    xor %edx, %edx
    div %r8d
    .rept DEPTH - 1
    lea 1(%rbx,%rdx,2), %eax
    xor %edx, %edx
    div %r8d
    .endr
#if REGISTER
    nop
    mov (%r10,%rdx,4), %r11d
    cmp $1, %r11d
#elif COPY
    mov %edx, %r11d
#if CLOBBER
    xor %r11d, %r11d
#else
    nop
#endif
    cmpl $1, (%r10,%r11,4)
#else
    nop
    nop
    cmpl $1, (%r10,%rdx,4)
#endif
    jne fail
    dec %ecx
    jne top
    xor %edi, %edi
    mov $60, %eax
    syscall
fail:
    ud2
.section .note.GNU-stack,"",@progbits
