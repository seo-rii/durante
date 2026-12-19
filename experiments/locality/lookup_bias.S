/* Fill the same 16 MiB table for every run. A 16-bit index selects
 * a byte at stride 256. The two sums use one-based visit numbers
 * across all passes, so they also check the order of the decisions. */
.global _start
.bss
.p2align 12
input:   .skip 4096
indices: .skip 2 * ROWS
output:  .skip 16
.set size, output - input
.p2align 12
table:   .skip 65536 * 256

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    movzbl input(%rip), %ebx
    lea table(%rip), %rdi
    mov %rdi, %rdx
    xor %eax, %eax
    jmp fill
.p2align 5
fill:
    mov %eax, %ecx
    and $63, %ecx
    mov %cl, (%rdx)
    add $256, %rdx
    inc %eax
    cmp $65536, %eax
    jne fill
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    mov $1, %r11d
pass:
    xor %esi, %esi
    lea indices(%rip), %rdx
    jmp head
.p2align 6
head:
    movzwl (%rdx,%rsi,2), %eax
    shl $8, %eax
    cmpb %bl, (%rdi,%rax)
    jb below
    add %r11, %r9
    jmp tail
below:
    add %r11, %r10
    jmp tail
    ud2
tail:
    inc %r11
    inc %esi
    cmp $ROWS, %esi
    jne head
    dec %r8d
    jne pass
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
.section .note.GNU-stack,"",@progbits
