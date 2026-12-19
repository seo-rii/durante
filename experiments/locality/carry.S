/* Keep the same trip count with different store-to-load distances.
 * The first DIST inputs retain their initial zero on every pass. */
.global _start
.bss
.p2align 12
source: .skip (WORDS + 8) * WIDTH
.p2align 12
other: .skip (WORDS + 8) * WIDTH

.text
_start:
    lea source(%rip), %r8
    lea TABLE(%rip), %r9
    mov $ROUNDS, %esi
outer:
#if REVERSE
    mov $(WORDS + 3), %ebx
#else
    mov $4, %ebx
#endif
    jmp inner
.p2align 5
inner:
#if COPY
    mov %rbx, %rdx
#define INDEX %rdx
#else
#define INDEX %rbx
#endif
#if WIDTH == 4
#define VALUE %eax
#else
#define VALUE %rax
#endif
    mov (%r8,INDEX,WIDTH), VALUE
    .rept DEPTH - 1
    add $1, VALUE
    .endr
#if RESET
    xor VALUE, VALUE
#else
    add $1, VALUE
#endif
    mov VALUE, (STEP * DIST * WIDTH)(BASE,INDEX,WIDTH)
#if COPY
    lea STEP(%rdx), %rbx
#elif REVERSE
    dec %rbx
#else
    inc %rbx
#endif
#if REVERSE
    cmp $3, %ebx
#else
    cmp $(WORDS + 4), %ebx
#endif
    jne inner
    dec %esi
    jne outer
    mov $1, %edi
    mov $1, %eax
#if REVERSE
    lea (4 - DIST) * WIDTH(BASE), %rsi
#else
    lea (WORDS + 3 + DIST) * WIDTH(BASE), %rsi
#endif
    mov $WIDTH, %edx
    syscall
    cmp $WIDTH, %eax
    jne fail
    mov $60, %eax
    xor %edi, %edi
    syscall
fail:
    ud2
.section .note.GNU-stack,"",@progbits
