/* Input is a mode and NODES link indices. Build the same fixed-size
 * arena for every walk. A node holds a real pointer and its own ID. */
.global _start
.bss
.p2align 12
arena:  .skip 64 * NODES
buffer: .skip 4 * (NODES + 1)

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea buffer(%rip), %rsi
    mov $(4 * (NODES + 1)), %edx
    syscall
    cmp $(4 * (NODES + 1)), %eax
    jne error
    mov (%rsi), %r15d
    cmp $1, %r15d
    ja error
    add $4, %rsi
    lea arena(%rip), %r8
    mov %r8, %rbx
    xor %ecx, %ecx
    jmp fill
.p2align 5
fill:
    mov (%rsi), %edx
    and $(NODES - 1), %edx
    shl $6, %edx
    add %r8, %rdx
    mov %rdx, (%rbx)
    mov %rcx, 8(%rbx)
    add $4, %rsi
    add $64, %rbx
    inc %ecx
    cmp $NODES, %ecx
    jb fill
    mov $VISITS, %r10d
    mov %r8, %rbx
    xor %r12d, %r12d
    xor %r13d, %r13d
    jmp *entries(,%r15,8)

/* Only the base of the payload load differs. Both walks carry the
 * loaded link into the next iteration. Sum and hash the IDs in order. */
.macro walk name, base
.p2align 6
\name:
    mov (%rbx), %rax
    test %rax, %rax
    jz 1f
    mov 8(\base), %rdx
    add %rdx, %r12
    lea (%r13,%r13,4), %r13
    add %rdx, %r13
    mov %rax, %rbx
    dec %r10d
    jnz \name
    jmp done
1:  jmp error
.endm
walk next, %rax
walk same, %rbx

done:
    cmp %r8, %rbx
    jne error
    mov %r12, buffer(%rip)
    mov %r13, buffer+8(%rip)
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
    .quad next, same
.section .note.GNU-stack,"",@progbits
