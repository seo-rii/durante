/* Read the first word of a moving page twice, in different conditional
 * blocks. The first block varies the provenance of its index. The next
 * block always uses the 64-bit reference index. */
.global _start
.bss
.p2align 12
table:  .skip PAGES * 4096
anchor: .skip 4
io:     .skip 24

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea io(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $4, %eax
    jne error
    mov (%rsi), %edi
    cmp $PAGES, %edi
    jae error
    lea table(%rip), %r14
    lea anchor(%rip), %r15
    mov $19, %r12d
    push %r12
    mov %r12d, (%r15)
    mov %r14, %rdx
    mov $1, %eax
    jmp fill
.p2align 6
fill:
    mov %eax, (%rdx)
    inc %eax
    add $4096, %rdx
    cmp %r15, %rdx
    jne fill
    xor %r13d, %r13d
    xor %ebx, %ebx
    xor %ebp, %ebp
    mov $VISITS, %ecx
    jmp prepare

.p2align 6
prepare:
    imul $STEP, %ecx, %r10d
    and %edi, %r10d
    shl $10, %r10d
    /* R8 has a different high half on each visit. R9D is a negative
     * index from the end of the table, with the upper half clear.
     * R11D points 32 pages away until the low word is replaced. */
    mov %ecx, %r8d
    shl $32, %r8
    or %r10, %r8
    lea -(PAGES * 1024)(%r10), %r9d
    mov %r10d, %r11d
    xor $32768, %r11d
    test %ecx, %ecx
    jnz first
    ud2

.p2align 6
first:
#if OVERRIDE
    mov %r11d, %esi
    mov %r10w, %si
#else
#if SIGNED
    movslq %r9d, %rdx
#else
    mov %r8d, %edx
#endif
    mov %rdx, %rsi
#endif
#if DIRECT
    mov (%r14,%r10,4), %eax
#elif SIGNED
    mov (%r15,%rsi,4), %eax
#else
    mov (%r14,%rsi,4), %eax
#endif
    /* Destroy the copied index before the successor is reached. */
#if STACK
    mov (%rsp), %esi
#elif EXTRA
    mov (%r15), %esi
#else
    mov %r12d, %esi
#endif
    imul %rcx, %rax
    add %rax, %r13
    add %rsi, %rbp
    test %ecx, %ecx
    jnz reference
    ud2

.p2align 6
reference:
    mov (%r14,%r10,4), %eax
    imul %rcx, %rax
    add %rax, %rbx
    dec %ecx
    jnz prepare

    mov %r13, io(%rip)
    mov %rbx, io+8(%rip)
    mov %rbp, io+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea io(%rip), %rsi
    mov $24, %edx
    syscall
    cmp $24, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
