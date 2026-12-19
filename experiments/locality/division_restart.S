/* Each row contains a run count, an iteration count and the expected
 * final remainder and sum of all run-ending remainders, modulo 2^64. */
.section .rodata
.p2align 4
table:
    .long RUNS1, TRIPS1
    .quad LAST1, SUM1
#if RUNS2
    .long RUNS2, TRIPS2
    .quad LAST2, SUM2
#endif
table_end:

.text
.globl _start
_start:
    lea table(%rip), %r13
    lea table_end(%rip), %r14
    movabs $SEED, %r11
    movabs $DELTA, %r12
    movabs $BASE, %rbx
    mov %r11, %rdx
    xor %r9d, %r9d
phase:
    mov (%r13), %r8d
    mov 4(%r13), %r10d
    xor %ebp, %ebp
restart:
#if DIGITS || CARRY
    mov %r11, %rax
#else
    mov %r11, %rdx
#endif
    mov %r10d, %ecx
    /* Between two inner runs within a phase there is one exit block
     * and one restart block. Each extra untaken JZ splits the latter.
     * Match the instruction count using NOP in unused slots. */
    .rept GAP_LIMIT - GAP
        test %r8d, %r8d
        nop
    .endr
    .rept GAP - 2
        test %r8d, %r8d
        jz fail
    .endr
    test %r8d, %r8d
    jnz inner
unreachable:
    jmp fail
.p2align 5
inner:
#if !DIGITS
    /* In carry mode the seed write above goes to the dead RAX.
     * RDX then connects the final DIV of one run to the next run. */
# if FREE
    lea (%r12,%r11), %rax
# else
    lea (%r12,%rdx), %rax
# endif
#endif
#if SIGNED
    cqto
    idivq %rbx
#else
    xor %edx, %edx
    divq %rbx
#endif
    dec %ecx
#if COPY
    lea (PREDICATE), %rsi
    test %rsi, %rsi
#else
    test PREDICATE, PREDICATE
#endif
    jnz inner
after:
#if DIGITS
    or %rax, %r9
    or %rcx, %r9
#endif
    add %rdx, %rbp
    dec %r8d
    jnz restart
check_phase:
    xor 16(%r13), %rbp
    or %rbp, %r9
    mov %rdx, %r15
    xor 8(%r13), %r15
    or %r15, %r9
    add $24, %r13
    cmp %r14, %r13
    jne phase
finish:
    test %r9, %r9
    jnz fail
    xor %edi, %edi
exit:
    mov $60, %eax
    syscall
fail:
    mov $1, %edi
    jmp exit
.section .note.GNU-stack,"",@progbits
