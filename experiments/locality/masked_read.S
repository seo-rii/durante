/* Three little-endian words: active bytes, permute, overwrite index.
 * Touch all 32 MiB in every arm, then read one vector per visit.
 * Every vector's low word is 0x80000000 | slot. The sign bit makes
 * the error branch predictable even though its input is the read. */
.global _start
.bss
.p2align 12
table:  .skip BYTES
args:   .skip 12
.p2align 3
output: .skip 24

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea args(%rip), %rsi
    mov $12, %edx
    syscall
    cmp $12, %eax
    jne error

    mov (%rsi), %r8d
    mov 4(%rsi), %r9d
    mov 8(%rsi), %r10d
    lea -16(%r8), %eax
    cmp $(BYTES-16), %eax
    ja error
    lea -1(%r8), %eax
    test %r8d, %eax
    jnz error
    cmp $1, %r9d
    ja error
    cmp $1, %r10d
    ja error

    sub $16, %r8d
    imul $0x9e3779b0, %r9d, %ebx
    inc %ebx
    neg %r9d
    and $1023, %r9d
    mov $0x80000000, %eax
    movd %eax, %xmm0
    mov $1, %eax
    movd %eax, %xmm1
    lea table(%rip), %rdi
    xor %ecx, %ecx
    jmp fill
.p2align 5
fill:
    movdqa %xmm0, (%rdi,%rcx)
    paddd %xmm1, %xmm0
    add $16, %ecx
    cmp $BYTES, %ecx
    jne fill

    xor %ecx, %ecx
    xor %r12d, %r12d
    xor %r13d, %r13d
    xor %r14d, %r14d
    test %r10d, %r10d
    jnz select_overwrite
    jmp retained
select_overwrite:
    jmp overwritten

/* On the low 21 bits, odd multiplication followed by XOR with
 * bits 11..20 is a permutation. Multiplier 1 and XOR mask 0 give
 * the identity. pmovmskb's destination is the only change to the
 * data flow. Writing EAX destroys the index before the successor. */
.macro traversal name, mask
.p2align 6
\name:
    mov %ecx, %eax
.rept 3
    imul %ebx, %eax
    mov %eax, %edx
    ror $11, %edx
    and %r9d, %edx
    xor %edx, %eax
.endr
    shl $4, %eax
    and %r8d, %eax
    movdqu (%rdi,%rax), %xmm0
    pmovmskb %xmm0, \mask
    test \mask, \mask
    jz error
    add \mask, %r13d
    movd %xmm0, %edx
    add %rdx, %r12
    cmp $PROBE, %ecx
    cmove %edx, %r14d
    inc %ecx
    cmp $(BYTES/16), %ecx
    jne \name
    jmp done
.endm
traversal retained, %edx
traversal overwritten, %eax

done:
    mov %r12, output(%rip)
    mov %r13, output+8(%rip)
    mov %r14, output+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $24, %edx
    syscall
    cmp $24, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
/* Keep both in-loop error checks on the same near-branch encoding. */
.p2align 7
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
