/* Each divisor is the table length. Both remainders index that table
 * directly. The two guests differ only in one SIB byte in the LEA:
 * use the first quotient or its independently prepared equal value. */
.bss
.p2align 12
table: .skip 8 * ENTRIES

.text
.global _start
_start:
    mov $ENTRIES, %ebx
    xor %ecx, %ecx
    jmp fill
.p2align 6
fill:
    mov %ecx, %eax
    xor $SALT, %eax
    mov %rax, table(,%rcx,8)
    inc %ecx
    cmp %ebx, %ecx
    jne fill

    movabs $BASE_B, %rdi
    mov $TRIPS, %ebp
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    xor %r12d, %r12d
    xor %r13d, %r13d
    xor %r14d, %r14d
    xor %r15d, %r15d
    jmp step
.p2align 6
step:
    /* RCX = q, RSI = q * ENTRIES + r. Odd steps permute the low
     * bits of the countdown. No result feeds the next iteration. */
    imul $Q_STEP, %ebp, %ecx
    add $Q_START, %ecx
    and $(ENTRIES - 1), %ecx
    movabs $BASE_Q, %rax
    add %rax, %rcx
    imul $R_STEP, %ebp, %esi
    add $R_START, %esi
    and $(ENTRIES - 1), %esi
    mov %rcx, %rax
    shl $BITS, %rax
    add %rax, %rsi
    jmp body
.p2align 6
body:
    mov %rsi, %rax
    xor %edx, %edx
#if SIZE == 32
    divl %ebx
#else
    divq %rbx
#endif
    add table(,%rdx,8), %r8
    add %rax, %r10
    lea (%rdi,INDEX), %rax
    xor %edx, %edx
#if SIZE == 32
    divl %ebx
#else
    divq %rbx
#endif
    add table(,%rdx,8), %r9
    add %rax, %r11
    .rept GROUPS
    add $3, %r12
    add $5, %r13
    add $7, %r14
    add $11, %r15
    .endr
    dec %ebp
    jne step

    /* Report two data sums, two quotient sums, the four independent
     * lanes, then the final first dividend and second remainder. */
    push %rdx
    push %rsi
    push %r15
    push %r14
    push %r13
    push %r12
    push %r11
    push %r10
    push %r9
    push %r8
    mov $1, %eax
    mov $1, %edi
    mov %rsp, %rsi
    mov $80, %edx
    syscall
    cmp $80, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
