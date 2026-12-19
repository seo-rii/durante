/* Each key is a byte offset into a private arena. Check the stored
 * page number at that offset and return the number of successful probes. */
.global _start
.bss
.p2align 12
offsets: .skip 4 * ROWS
arena:   .skip 4096 * PAGES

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
    mov %rbx, %rdx
    xor %ecx, %ecx
fill:
    mov %ecx, (%rdx)
    add $4096, %rdx
    inc %ecx
    cmp $PAGES, %ecx
    jb fill
    mov $ROUNDS, %r8d
    xor %r10d, %r10d
pass:
    lea offsets(%rip), %rsi
    jmp key

.p2align 6
key:
    mov (%rsi), %eax
    and $(4096 * (PAGES - 1)), %eax
    mov %eax, %edx
    shr $12, %edx
    jmp probe

/* Force the sole comparison address to become available inside
 * this block. The key read and the loop latch have separate blocks. */
.p2align 5
probe:
    add %rbx, %rax
    cmp %edx, (%rax)
    jne error
    inc %r10
    add $4, %rsi
    cmp %rbx, %rsi
    jne key
    dec %r8d
    jne pass
    mov %r10, offsets(%rip)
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
