/* Relax one candidate per word unless it is UINT32_MAX. A regular
 * input file contains a layout index and all three initial arrays.
 * Emit the complete arrays including every skipped or unused word. */
.global _start
.bss
.p2align 12
input:  .skip 4096
source: .skip 4 * ROWS
cost:   .skip 4 * ROWS
other:  .skip 4 * ROWS
end:
.set size, end - input
.set result, end - source

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov (%rsi), %eax
    cmp $layouts, %eax
    jae error
    imul $48, %eax, %eax
    lea config(%rip), %rdi
    add %rax, %rdi
    mov (%rdi), %rax
    mov 8(%rdi), %rbx
    mov 16(%rdi), %rbp
    mov 24(%rdi), %r13
    mov 32(%rdi), %r14
    mov 40(%rdi), %r15
    mov %rbx, %rsi
    sub %rbp, %rsi
    lea cost-4(%rip), %r11
    mov $7, %r10d
    mov $ROUNDS, %r12d
    jmp pass
pass:
    mov %rbx, %r8
    mov %rbp, %rdx
    mov $ROWS, %edi
    jmp *%rax

/* Both arms advance their cursors identically. An exit costs one
 * direct jump regardless of which arm handles the final word. */
.macro advance form
    .ifc \form,indexed
    sub $4, %rdx
    cmp %rdx, %r11
    .else
    add %r13, %r8
    add %r14, %rdx
    dec %edi
    .endif
    jne \form
    jmp latch
    ud2
.endm

.macro scan form
.p2align 6
\form:
    .ifc \form,indexed
    mov (%rdx,%rsi), %ecx
    .else
    mov (%r8), %ecx
    .endif
    cmp $-1, %ecx
    je skip_\form
    mov (%rdx), %r9d
    add %r10d, %ecx
    cmp %r9d, %ecx
    cmova %r9d, %ecx
    .ifc \form,indexed
    mov %ecx, (%rdx)
    .else
    mov %ecx, (%rdx,%r15)
    .endif
    advance \form
skip_\form:
    advance \form
.endm
scan indexed
scan stepped

latch:
    dec %r12d
    jnz pass
    mov $1, %eax
    mov $1, %edi
    lea source(%rip), %rsi
    mov $result, %edx
    syscall
    cmp $result, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall

.section .rodata
/* Entry, initial source and cost addresses, their byte increments,
 * and the displacement from cost to the store. In the neighbor walk
 * the first read uses other[0] as a zero boundary value. */
config:
    .quad indexed, cost-4,  other-4, -4, -4, 0
    .quad indexed, other-4, other-4, -4, -4, 0
    .quad indexed, other,   other-4, -4, -4, 0
    .quad stepped, cost-4,  other-4, -4, -4, 0
    .quad stepped, source,  cost,     4,  4, 0
    .quad stepped, source,  other-4,  4, -4, 0
    .quad stepped, source,  other-4,  0, -4, 0
    .quad stepped, cost-4,  cost,    -4,  0, 0
    .quad stepped, cost-4,  other-4, -4, -4, other-cost
.set layouts, (. - config) / 48
.section .note.GNU-stack,"",@progbits
