/* Read two affine u32 chains and walk them from index zero. One ALU
 * recurrence per site is independent of both address chains. Move only
 * the second loop, leaving dead bytes behind direct branches. */
.global _start
.bss
.p2align 12
left:  .skip 1 << 24
right: .skip 1 << 21
data:  .skip 36

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea data(%rip), %rsi
    mov $36, %edx
    syscall
    cmp $36, %eax
    jne invalid
    lea left(%rip), %rdi
    mov data(%rip), %ebx
    mov data+4(%rip), %r14d
    mov data+8(%rip), %r15d
    xor %edx, %edx
    jmp fill_a
.org 64
fill_a:
    mov %edx, %eax
    imul %r14d, %eax
    add %r15d, %eax
    and %ebx, %eax
    mov %eax, (%rdi,%rdx,4)
    inc %edx
    cmp %ebx, %edx
    jbe fill_a
    lea right(%rip), %rsi
    mov data+12(%rip), %ebx
    mov data+16(%rip), %r14d
    mov data+20(%rip), %r15d
    xor %edx, %edx
    jmp fill_b
.org 128
fill_b:
    mov %edx, %eax
    imul %r14d, %eax
    add %r15d, %eax
    and %ebx, %eax
    mov %eax, (%rsi,%rdx,4)
    inc %edx
    cmp %ebx, %edx
    jbe fill_b
    mov data+24(%rip), %esi
    add %rdi, %rsi
    mov data+28(%rip), %r11d
    mov data+32(%rip), %r10d
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r12d, %r12d
    xor %r13d, %r13d
    jmp outer
.org 192
outer:
    mov %r11d, %ecx
    jmp walk_a
.org 208
walk_a:
    mov (%rdi,%r8,4), %r8d
    add $3, %r12d
    dec %ecx
    jnz walk_a
    mov %r11d, %ecx
    jmp walk_b
.org SECOND_PC
walk_b:
    mov (%rsi,%r9,4), %r9d
    add $5, %r13d
    dec %ecx
    jnz walk_b
    dec %r10d
    jnz outer
    mov %r8d, data(%rip)
    mov %r9d, data+4(%rip)
    mov %r12d, data+8(%rip)
    mov %r13d, data+12(%rip)
    mov $1, %eax
    mov $1, %edi
    lea data(%rip), %rsi
    mov $16, %edx
    syscall
    mov $60, %eax
    xor %edi, %edi
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
