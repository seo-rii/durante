/* Read one word per visit. Only the LEA destination differs.
 * The key block replaces RBX before it is used again. */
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
    mov %rcx, (%rbx)
    add $64, %rbx
    inc %ecx
    cmp $ROWS, %ecx
    jb fill

    lea arena(%rip), %r12
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    mov $1, %r10d
pass:
    lea offsets(%rip), %rsi
    jmp key
.p2align 6
key:
    mov (%rsi), %ebx
    add %r12, %rbx
    jmp visit
.p2align 5
visit:
    mov (%rbx), %rax
#if ADVANCE
    lea 64(%rbx), %rbx
#else
    lea 64(%rbx), %rdx
#endif
    imul %r10, %rax
    add %rax, %r9
    inc %r10
    add $4, %rsi
    cmp %r12, %rsi
    jne key
    dec %r8d
    jne pass

    mov %r9, offsets(%rip)
    mov $1, %eax
    mov $1, %edi
    lea offsets(%rip), %rsi
    mov $8, %edx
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
