/* The registered input initializes 192 counters and supplies 3072 keys.
 * LEA computes the read and write address once. Loading the old counter
 * destroys the key, leaving the address in RDX through the back edge. */
.global _start
.bss
.p2align 12
counters: .skip KEYS * 4
.p2align 12
keys:     .skip ROWS * 4
.set size, . - counters

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea counters(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov %rsi, %r10
    lea keys(%rip), %rsi
    mov $ROUNDS, %r8d
pass:
    xor %ecx, %ecx
    jmp visit
.p2align 6
visit:
    mov (%rsi,%rcx,4), %eax
    lea (%r10,%rax,4), %rdx
    mov (%rdx), %eax
    add $1, %eax
    mov %eax, (%rdx)
    inc %ecx
    cmp $ROWS, %ecx
    jb visit
    dec %r8d
    jne pass
    mov $1, %eax
    mov $1, %edi
    mov %r10, %rsi
    mov $(KEYS * 4), %edx
    syscall
    cmp $(KEYS * 4), %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
