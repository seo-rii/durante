/* Input: entry layout, hops per group, number of groups, step in words.
 * Each word holds an actual pointer into the same page-aligned ring. */
.global _start
.bss
.p2align 12
ring:   .skip 8 * WORDS
buffer: .skip 16

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea buffer(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    mov (%rsi), %eax
    cmp $1, %eax
    ja error
    mov 4(%rsi), %r10d
    lea -2(%r10), %ecx
    cmp $14, %ecx
    ja error
    mov 8(%rsi), %r11d
    lea -1(%r11), %ecx
    cmp $VISITS, %ecx
    jae error
    mov 12(%rsi), %r12d
    lea ring(%rip), %rdi
    xor %ecx, %ecx
    jmp fill
.p2align 5
fill:
    lea (%rcx,%r12), %edx
    and $(WORDS - 1), %edx
    lea (%rdi,%rdx,8), %rdx
    mov %rdx, (%rdi,%rcx,8)
    inc %ecx
    cmp $WORDS, %ecx
    jne fill
    mov %rdi, %rbx
    xor %r9d, %r9d
    jmp *entries(,%rax,8)

/* Move the same two-byte NOP (XCHG AX,AX) across the jump. The
 * remaining fill bytes are never executed. Both back edges target a
 * 64-byte aligned loop, with the padded entry in a distinct history slot. */
.macro walk name, padded
.p2align 6
group_\name:
    xor %eax, %eax
.if !\padded
    .byte 0x66, 0x90
.endif
    jmp entry_\name
.p2align 5
.fill 32 - 2 * \padded, 1, 0x90
entry_\name:
.if \padded
    .byte 0x66, 0x90
.endif
loop_\name:
    inc %eax
    mov (%rbx), %rbx
    cmp %r10d, %eax
    jne loop_\name
    /* No read in this successor. The last hop has no observed pair. */
    mov %rbx, %r8
    sub %rdi, %r8
    add %r8, %r9
    dec %r11d
    jne group_\name
    jmp done
.endm

walk direct, 0
walk padded, 1

done:
    mov %r8, buffer(%rip)
    mov %r9, buffer+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea buffer(%rip), %rsi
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

.section .rodata
entries:
    .quad group_direct, group_padded
.section .note.GNU-stack,"",@progbits
