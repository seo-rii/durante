/* Preorder forest. A zero byte introduces two children, every other
 * byte is a leaf. Hash the subtree sums in return order modulo 2^64. */
.global _start
.bss
.p2align 12
input:  .skip CAPACITY
output: .skip 16

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $CAPACITY, %edx
    syscall
    test %eax, %eax
    jle error
    lea (%rsi,%rax), %rdi
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
pass:
    lea input(%rip), %rsi
root:
    call visit
    add %rax, %r9
    cmp %rdi, %rsi
    jb root
    jne error
    dec %r8d
    jnz pass
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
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

.p2align 6
visit:
    movzbl (%rsi), %eax
    inc %rsi
    test %eax, %eax
    jnz finish
    call visit
    push %rax
    call visit
    pop %rdx
    add %rdx, %rax
finish:
    lea (%r10,%r10,8), %r10
    add %rax, %r10
    ret
.section .note.GNU-stack,"",@progbits
