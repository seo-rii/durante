/* Four u32s: half-table mask, separate layers, double step, shuffle.
 * Touch the entire backing allocation in every arm. Each word holds
 * its absolute position so the sums also check the table selection. */
.global _start
.text
_start:
    xor %eax,%eax
    xor %edi,%edi
    lea input(%rip),%rsi
    mov $16,%edx
    syscall
    cmp $16,%eax
    jne error
    mov (%rsi),%r13d
    cmp $(CAPACITY/16),%r13d
    jae error
    lea 1(%r13),%eax
    test %r13d,%eax
    jne error
    mov 4(%rsi),%r12d
    cmp $1,%r12d
    ja error
    mov 8(%rsi),%r10d
    cmp $1,%r10d
    ja error
    mov 12(%rsi),%esi
    cmp $1,%esi
    ja error

    imul $0x9e3779b0,%esi,%r14d
    inc %r14d
    imul $0x85ebca6a,%esi,%ebx
    inc %ebx
    neg %esi
    imul $-8,%r10,%r10
    sub $8,%r10
    lea 8(,%r13,8),%eax
    imul %rax,%r12
    movdqa seed(%rip),%xmm0
    movdqa delta(%rip),%xmm1
    lea table(%rip),%rdi
    xor %eax,%eax
    jmp fill

.p2align 5
fill:
    movdqa %xmm0,(%rdi,%rax,4)
    paddd %xmm1,%xmm0
    add $4,%eax
    cmp $CAPACITY,%eax
    jne fill

    lea slots+128(%rip),%rbp
    mov %rbp,%r8
    mov $8,%eax
pointers:
    add %r10,%r8
    mov %rdi,(%r8)
    add %r12,%rdi
    dec %eax
    jne pointers
    mov %r8,%r15
    mov %rbp,%r8
    xor %r9d,%r9d
    xor %r11d,%r11d
    xor %r12d,%r12d
    jmp indices

/* Visit 8*k+d gives 9*k+d at depth d. Each depth therefore
 * permutes each power-of-two half even before the optional mix. */
.p2align 5
indices:
    mov %r12d,%ecx
    shr $3,%ecx
    add %r12d,%ecx
    mov %ecx,%edx
    imul %r14d,%ecx
    imul %ebx,%edx
    and %r13d,%ecx
    and %r13d,%edx
    mov %ecx,%eax
    shr $5,%eax
    and %esi,%eax
    xor %eax,%ecx
    mov %edx,%eax
    shr $7,%eax
    and %esi,%eax
    xor %eax,%edx
    lea 1(%r13,%rdx),%edx
    cmp %r15,%r8
    cmove %rbp,%r8
    add %r10,%r8
    jmp lookup

/* The pointer load feeds both reads. Each read kills its own
 * 32-bit entry index. Neither address needs the other result. */
.p2align 5
lookup:
    mov (%r8),%rdi
    mov (%rdi,%rcx,4),%ecx
    mov (%rdi,%rdx,4),%edx
    add %rcx,%r9
    add %rdx,%r11
    inc %r12d
    cmp $VISITS,%r12d
    jne indices
    mov %r9,output(%rip)
    mov %r11,output+8(%rip)
    mov %rcx,output+16(%rip)
    mov %rdx,output+24(%rip)
    mov $1,%eax
    mov $1,%edi
    lea output(%rip),%rsi
    mov $32,%edx
    syscall
    cmp $32,%eax
    jne error
    xor %edi,%edi
    mov $60,%eax
    syscall
error:
    mov $1,%edi
    mov $60,%eax
    syscall

.section .rodata
.p2align 4
seed:   .long 0,1,2,3
delta:  .long 4,4,4,4
.bss
.p2align 12
table:  .skip CAPACITY*4
slots:  .skip 128
input:  .skip 16
output: .skip 32
.section .note.GNU-stack,"",@progbits
