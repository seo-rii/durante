/* Select the maximum of four unsigned words with CMOV. Partition the
 * sum by parity, adding the outer counter to record the order. Also
 * add each running maximum to a fixed source and put the result in
 * a fixed destination. Only the aliasing form carries that sum. */
.global _start
.bss
.p2align 12
input:  .skip 4096
rows:   .skip 16 * ROWS
state:  .skip 68
output: .skip 20
.set size, state - input

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    lea state(%rip), %r12
    mov input(%rip), %r13d
    and $64, %r13d
    add %r12, %r13
    lea rows(%rip), %rbp
    lea state(%rip), %rdi
    mov %rbp, %rsi
    mov $VISITS, %ebx
    xor %r14d, %r14d
    xor %r9d, %r9d
    xor %r10d, %r10d
    cmpb $0, input+1(%rip)
    jne memory
    jmp outer_reg
memory:
    jmp outer_mem

.macro scan form
.p2align 6
outer_\form:
    xor %eax, %eax
    mov $4, %ecx
    jmp inner_\form
.p2align 4
inner_\form:
    mov (%rsi), %edx
    cmp %edx, %eax
    cmovb %edx, %eax
    .ifc \form,reg
    mov %r14d, %r8d
    add %eax, %r8d
    mov %r8d, %r15d
    .else
    mov (%r12), %r8d
    add %eax, %r8d
    mov %r8d, (%r13)
    .endif
    add $4, %rsi
    dec %ecx
    jnz inner_\form
    test $1, %al
    jnz odd_\form
    add %ebx, %eax
    add %rax, %r9
    jmp latch_\form
odd_\form:
    add %ebx, %eax
    add %rax, %r10
    jmp latch_\form
    ud2
latch_\form:
    cmp %rdi, %rsi
    cmove %rbp, %rsi
    dec %ebx
    jnz outer_\form
    .ifc \form,reg
    mov %r15d, %eax
    .else
    mov (%r13), %eax
    .endif
    jmp done
    ud2
.endm
scan reg
scan mem

done:
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
    mov %eax, output+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $20, %edx
    syscall
    cmp $20, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
