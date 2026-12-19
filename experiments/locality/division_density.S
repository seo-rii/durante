/* Each phase divides the same increasing sequence of positive 64-bit
 * integers. For i starting at 1, D_i = (Q+i)*BASE + R+i. In the chain
 * the previous quotient (DIV) or remainder (IDIV) supplies the extra
 * unit of stride. In the free loop the offset alone advances by BASE+1. */
.text
.globl _start
_start:
    movabs $BASE, %rbx
    movabs $STEP, %r12
    xor %r8d, %r8d
    xor %r9d, %r9d

.macro phase name, op, result, seed
    movabs $\seed, %r14
    mov %r14, \result
    movabs $(FIRST - \seed), %r10
    mov $TRIPS, %ecx
    jmp \name
.p2align 6
\name:
    .rept WIDTH
#if CHAIN
    lea (%r10,\result), %rax
#else
    lea (%r10,%r14), %rax
#endif
    add %r12, %r10
    xor %edx, %edx
    \op %rbx
    add %rax, %r8
    add %rdx, %r9
    .endr
    /* Reserve three control slots per divide. Only the last three
     * slots contain the loop control. No branches split the divides. */
    .rept 3 * (WIDTH - 1)
    nop
    .endr
#if TAIL
    jmp 1f
    ud2
1:
#else
    nop
#endif
    dec %ecx
    jnz \name
.endm

    phase quotient, divq, %rax, Q
    phase remainder, idivq, %rdx, R

    /* Return both sums in little-endian order, quotient first. */
    push %r9
    push %r8
    mov $1, %eax
    mov $1, %edi
    mov %rsp, %rsi
    mov $16, %edx
    syscall
    xor %edi, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
