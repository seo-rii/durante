/* Four-byte slots give every load the same address trace. Only the low
 * WIDTH bytes feed back. Each chain starts at an untouched input slot. */
.global _start
.bss
.p2align 12
slots: .skip (WORDS + 5) * 4

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea slots(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    movl $0xa5a5a5a5, (WORDS - 1 + DIST) * 4(%rsi)
    mov $ROUNDS, %ecx
outer:
    xor %ebx, %ebx
    jmp inner
.p2align 6
inner:
#if WIDTH == 1
#if SIGNED
    movsbl (%rsi,%rbx,4), %eax
#else
    movzbl (%rsi,%rbx,4), %eax
#endif
#define VALUE %al
#elif WIDTH == 2
#if SIGNED
    movswl (%rsi,%rbx,4), %eax
#else
    movzwl (%rsi,%rbx,4), %eax
#endif
#define VALUE %ax
#elif WIDTH == 4
    mov (%rsi,%rbx,4), %eax
#define VALUE %eax
#else
#error Unsupported width
#endif
    .rept DEPTH - 1
    add $1, %eax
    .endr
#if RESET
    xor %eax, %eax
#else
    add $1, %eax
#endif
    mov VALUE, (DIST * 4)(%rsi,%rbx,4)
    inc %rbx
    cmp $WORDS, %ebx
    jne inner
    dec %ecx
    jne outer
    /* Report both the last slot (with untouched sentinel bytes) and
     * EAX. Truncating the result alone would hide a wrong extension. */
    mov %eax, (WORDS + DIST) * 4(%rsi)
    lea (WORDS - 1 + DIST) * 4(%rsi), %rsi
    mov $1, %edi
    mov $8, %edx
    mov $1, %eax
    syscall
    cmp $8, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
