/* Minimum cost on a grid. Down costs two, right costs three and
 * moving diagonally into column j costs weights[j-1]. Read the hot
 * weights before the second stream, the preceding row of costs. */
.global _start
.bss
.p2align 12
table:   .skip ROWS * WORDS * 8
trace:   .skip PASSES * (ROWS - 1) * 8
.p2align 12
         .skip 4092
input:   .skip 4
weights: .skip WORDS - 1

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $(WORDS + 3), %edx
    syscall
    cmp $(WORDS + 3), %eax
    jne error
    mov (%rsi), %eax
    cmp $12, %eax
    jae error
    /* Pay the same first-write cost for all layouts, including the
     * pages outside the two-row ring. This is part of native time. */
    lea table(%rip), %rdi
    mov $(ROWS * WORDS * 8 / 4096), %ecx
    jmp touch
touch:
    movb $0, (%rdi)
    add $4096, %rdi
    dec %ecx
    jnz touch
    lea table(%rip), %rbp
    lea trace(%rip), %rbx
    lea weights(%rip), %rsi
    mov $PASSES, %r12d
    /* Bit zero chooses a row mask of one or ROWS-1. */
    mov %eax, %r13d
    and $1, %r13d
    neg %r13d
    or $1, %r13d
    and $(ROWS - 1), %r13d
    shr %eax
    jmp *dispatch(,%rax,8)

.macro load width, base, offset, lo, full
    .if \width == 2
    movzwl \offset(\base,%rcx,\width), \lo
    .elseif \width == 4
    mov \offset(\base,%rcx,\width), \lo
    .else
    mov \offset(\base,%rcx,\width), \full
    .endif
.endm

.macro grid name, width, slot, reload
\name:
    xor %eax, %eax
    xor %ecx, %ecx
    mov %rbp, %r8
    jmp first_\name
first_\name:
    mov \slot, (%r8,%rcx,\width)
    add $3, %eax
    inc %ecx
    cmp $WORDS, %ecx
    jne first_\name
    mov $1, %edi
row_\name:
    mov %edi, %r14d
    and %r13d, %r14d
    imul $(WORDS * \width), %r14d, %r14d
    lea (%rbp,%r14), %r9
    lea (%rdi,%rdi), %eax
    mov \slot, (%r9)
    mov $1, %ecx
    jmp cell_\name
.p2align 6
cell_\name:
    movzbl -1(%rsi,%rcx), %edx
    load \width, %r8, -\width, %r10d, %r10
    add %r10, %rdx
    load \width, %r8, 0, %r10d, %r10
    .if \reload
    load \width, %r9, -\width, %r11d, %r11
    .else
    mov %rax, %r11
    .endif
    add $3, %r11
    add $2, %r10
    cmp %r11, %r10
    cmova %r11, %r10
    mov %rdx, %rax
    cmp %r10, %rax
    cmova %r10, %rax
    mov \slot, (%r9,%rcx,\width)
    inc %rcx
    cmp $WORDS, %rcx
    jne cell_\name
    /* Return the selected byte offset and rightmost cost on every
     * row of both passes, plus the final row read back from memory. */
    mov %r14d, (%rbx)
    mov %eax, 4(%rbx)
    add $8, %rbx
    mov %r9, %r8
    inc %edi
    cmp $ROWS, %edi
    jne row_\name
    dec %r12d
    jne \name
    mov $(WORDS * \width), %r13d
    jmp output
.endm
grid reg16, 2, %ax, 0
grid mem16, 2, %ax, 1
grid reg32, 4, %eax, 0
grid mem32, 4, %eax, 1
grid reg64, 8, %rax, 0
grid mem64, 8, %rax, 1

output:
    mov $1, %eax
    mov $1, %edi
    lea trace(%rip), %rsi
    mov $(PASSES * (ROWS - 1) * 8), %edx
    syscall
    cmp %edx, %eax
    jne error
    mov $1, %eax
    mov %r9, %rsi
    mov %r13d, %edx
    syscall
    cmp %edx, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .rodata
dispatch:
    .quad reg16, mem16, reg32, mem32, reg64, mem64
.section .note.GNU-stack,"",@progbits
