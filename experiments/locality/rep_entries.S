/* Input is two little-endian uint32s: bytes per REP, then repetitions.
 * All variants visit the same hot buffers, even at zero REP length. */
.global _start
.bss
.balign 4096
source: .skip LIMIT
.skip 64
target: .skip LIMIT + 8
input: .skip 8

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne invalid
    mov (%rsi), %r14d
    mov 4(%rsi), %r15d
    cmp $LIMIT, %r14d
    ja invalid
    test $7, %r14d
    jnz invalid
    shr $SHIFT, %r14d
    test %r15d, %r15d
    jz invalid

    /* Number the source words from one. Set the whole destination and
     * one extra guard word to all ones without any other REP entries. */
    lea source(%rip), %r12
    lea target(%rip), %r13
    mov $(LIMIT / 8), %ecx
    movq $-1, LIMIT(%r13)
touch:
    mov %rcx, -8(%r12,%rcx,8)
    movq $-1, -8(%r13,%rcx,8)
    dec %ecx
    jnz touch

    cld
    movabs $0xa5a5a5a5a5a5a5a5, %rax
entry:
    mov %r12, %rsi
    mov %r13, %rdi
    mov %r14d, %ecx
#if !NOP
    rep OP
#elif SHIFT
    nopl %eax
#else
    data16 nop
#endif
    dec %r15d
    jnz entry

    /* Verify every byte in the prefix, unused suffix and guard via stdout. */
    mov $1, %eax
    mov $1, %edi
    mov %r13, %rsi
    mov $(LIMIT + 8), %edx
    syscall
    cmp $(LIMIT + 8), %eax
    jne invalid
    mov $60, %eax
    xor %edi, %edi
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
