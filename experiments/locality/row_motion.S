/* A regular file gives form, width in words, first row, then a page-aligned
 * array of links. Touch every page of the maximum table at both widths.
 * Store the next row at column three, including the links between bands. */
.global _start
.bss
.p2align 12
input:  .skip 4096
links:  .skip 4 * ROWS
table:  .skip 64 * ROWS
output: .skip 40
.set size, table - input

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov (%rsi), %ebx
    cmp $1, %ebx
    ja error
    mov 4(%rsi), %r12d
    lea -8(%r12), %edx
    cmp $8, %edx
    ja error
    mov 8(%rsi), %ecx
    and $(ROWS - 1), %ecx
    lea table(%rip), %rdi
    xor %eax, %eax
    jmp touch
.p2align 5
touch:
    movb $0, (%rdi,%rax)
    add $4096, %eax
    cmp $(64 * ROWS), %eax
    jb touch
    lea links(%rip), %r14
    mov $3, %r13d
    mov %r13, %rdx
    xor %r11d, %r11d
    jmp fill
.p2align 5
fill:
    mov (%r14,%r11,4), %eax
    and $(ROWS - 1), %eax
    mov %eax, (%rdi,%rdx,4)
    add %r12, %rdx
    inc %r11d
    cmp $ROWS, %r11d
    jb fill
    mov $VISITS, %r8d
    xor %r11d, %r11d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r14d, %r14d
    xor %r15d, %r15d
    mov %ecx, %ebp
    jmp *entries(,%rbx,8)

/* Accumulate both visited indices and absolute distances in rows.
 * A sum of prefixes for each quantity checks the order too. */
.macro checksum
    add %rcx, %r9
    add %r9, %r10
    mov %rcx, %rax
    sub %rbp, %rax
    mov %rcx, %rbp
    mov %rax, %rdx
    neg %rdx
    cmovns %rdx, %rax
    add %rax, %r14
    add %r14, %r15
.endm

/* Both paths execute sixteen instructions per visit. Even the largest
 * possible distance prefix sum is below 2^64, so JC never branches. */
.p2align 6
direct:
    imul %r12, %rcx
    add %r13, %rcx
    movslq (%rdi,%rcx,4), %rcx
    checksum
    inc %r11d
    cmp %r8d, %r11d
    jb direct
    jmp done
.p2align 6
split:
    imul %r12, %rcx
    lea (%rcx,%r13), %rdx
    movslq (%rdi,%rdx,4), %rcx
    checksum
    jc error
    dec %r8d
    jnz split
    jmp done
    ud2
done:
    mov %rcx, output(%rip)
    mov %r9, output+8(%rip)
    mov %r10, output+16(%rip)
    mov %r14, output+24(%rip)
    mov %r15, output+32(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $40, %edx
    syscall
    cmp $40, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall

.section .rodata
entries: .quad direct, split
.section .note.GNU-stack,"",@progbits
