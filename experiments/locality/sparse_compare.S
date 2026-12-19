/* Each offset selects one line. Mask the input and write the low
 * byte of each line number to a separate arena on every run. */
.global _start
.bss
.p2align 12
offsets: .skip 4 * ROWS
arena:   .skip 64 * ROWS

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea offsets(%rip), %rsi
    mov $(4 * ROWS), %edx
    syscall
    cmp $(4 * ROWS), %eax
    jne error
    lea arena(%rip), %rbx
    xor %ecx, %ecx
    jmp fill
.p2align 5
fill:
    andl $(64 * (ROWS - 1)), (%rsi,%rcx,4)
    mov %cl, (%rbx)
    add $64, %rbx
    inc %ecx
    cmp $ROWS, %ecx
    jb fill

    lea arena(%rip), %rbx
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
pass:
    lea offsets(%rip), %rsi
    jmp head
.p2align 6
head:
    /* Only the index load changes. The same LEA advances both scans. */
    lea 4(%rsi), %rdi
#if CALCULATED
    mov -4(%rdi), %eax
#else
    {disp8} mov (%rsi), %eax
#endif
    testb $1, (%rbx,%rax)
    jne one
    add %r11, %r9
    jmp join
one:
    add %r11, %r10
    jmp join
    ud2
join:
    inc %r11
    mov %rdi, %rsi
    cmp %rbx, %rsi
    jne head
    dec %r8d
    jne pass

    mov %r9, offsets(%rip)
    mov %r10, offsets+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea offsets(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
