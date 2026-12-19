/* The table and the register enumerate the same unsigned 32-bit values.
 * Moving the independent LEA changes when the next key is prepared but
 * not the flags or the number of instructions. Store full words to make
 * the upper bits of EAX observable even in the direct-output control. */
.global _start
.bss
.p2align 12
        .skip 4096 - 12
args:   .skip 12
table:  .skip 4 * ROWS
output: .skip 4 * ROWS + 4

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea args(%rip), %rsi
    mov $(12 + 4 * ROWS), %edx
    syscall
    cmp $(12 + 4 * ROWS), %eax
    jne error
    mov (%rsi), %r9d
    mov 4(%rsi), %r8d
    mov 8(%rsi), %r10d
    lea table(%rip), %rsi
    lea output(%rip), %rdi
    mov $ROUNDS, %ebx
pass:
    mov %r9d, %r11d
    mov $-1, %eax
    xor %ecx, %ecx
    jmp inner

.p2align 6
inner:
#if CLEAR
    /* A neutral REX prefix matches MOVZX's three bytes. */
    {rex} xor %eax, %eax
#endif
#if MEMORY
    cmp %r10d, (%rsi,%rcx,4)
#else
    cmp %r10d, %r11d
#endif
    setb %al
#if !CLEAR && !GAP
    movzbl %al, %eax
#endif
    lea (%r11,%r8), %r11d
#if GAP
    movzbl %al, %eax
#endif

#if SELECT
    test %eax, %eax
    cmovne %r8d, %eax
#elif DEPTH
    add $384, %eax
    xor %ecx, %eax
#if DEPTH == 5
    lea 3(%rax,%rax,4), %eax
    add %r9d, %eax
    xor %r8d, %eax
#endif
#endif
    mov %eax, (%rdi,%rcx,4)
    inc %ecx
    cmp $ROWS, %ecx
    jne inner
    dec %ebx
    jne pass

    mov %r11d, (4 * ROWS)(%rdi)
    mov %rdi, %rsi
    mov $1, %eax
    mov $1, %edi
    mov $(4 * ROWS + 4), %edx
    syscall
    cmp $(4 * ROWS + 4), %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
