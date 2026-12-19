/* Each pass reduces 4096 consecutive words. The fourth instruction
 * produces a scalar from the sum/min/xor, the independent input lane
 * or integer arithmetic alone. Validate it before consuming the final
 * reduction. The three SIMD loops per operation have equal byte length.
 * The scalar minimum replaces the reduction and transfer with CMP/CMOVG. */
#if EXTRACT == 3
# define MOVE mov
# define ACCUM %esi
# define INPUT %eax
#else
# define MOVE movd
# define ACCUM %xmm0
# define INPUT %xmm1
#endif
.global _start
.section .rodata
.p2align 12
table:
    .set i, 1
    .rept WORDS
    .long (i * 0x9e3779b1) & 0xffffffff
    .set i, i + 1
    .endr
seed: .long 0x7fffffff
.bss
output: .skip 4

.text
_start:
    lea table(%rip), %rbp
    mov $WORDS, %edi
    mov $ROUNDS, %r8d
    xor %edx, %edx
    jmp pass
pass:
    MOVE seed(%rip), ACCUM
    xor %ecx, %ecx
    jmp again
.p2align 6
again:
    MOVE (%rbp,%rcx,4), INPUT
    add $1, %rcx
#if EXTRACT == 3
    cmp %eax, %esi
    cmovg %eax, %esi
#else
    REDUCE %xmm1, %xmm0
#if EXTRACT == 2
    movd %xmm0, %eax
#elif EXTRACT == 1
    movd %xmm1, %eax
#else
    lea 17(%rcx,%rcx), %eax
#endif
#endif
    cmp %ecx, %edi
    jg again
    cmp $CHECK, %eax
    jne error
    MOVE ACCUM, %eax
    add %eax, %edx
    dec %r8d
    jnz pass
    mov %edx, output(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $4, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
