/* The input supplies the sweep length, pass count, second pointer offset,
 * step and initial words. Keep guards at both ends of the updated range.
 * The separate array starts one cache line past a multiple of 4 KiB. */
.global _start
.bss
.p2align 12
args:  .skip 64
left:  .skip CAPACITY * 4 + 64
right: .skip CAPACITY * 4
.set size, . - args

.macro advance
latch:
    add $4, %rsi
    add %r9, %rdi
    jmp update
.endm

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea args(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov (%rsi), %r12d
    mov 4(%rsi), %r13d
    movslq 8(%rsi), %r8
    movslq 12(%rsi), %r9
    lea left(%rip), %r10
    lea (%r10,%r8), %r11
pass:
    mov %r10, %rsi
    mov %r11, %rdi
    mov %r12d, %ecx
    jmp update
.p2align 6
update:
    mov (%rsi), %eax
    mov (%rdi), %edx
    lea (%rax,%rdx,2), %eax
    mov %eax, (%rsi)
    dec %ecx
#if FALLTHROUGH
    je .Lendpass
    advance
.Lendpass:
#else
    jne latch
#endif
    dec %r13d
    jne pass
    mov $1, %eax
    mov $1, %edi
    lea -4(%r10), %rsi
    lea 8(,%r12,4), %edx
    syscall
    cmp %edx, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.p2align 5
#if FALLTHROUGH
    /* Preserve the original text extent after moving the latch. */
    .skip .Lendpass - latch, 0x90
#else
    advance
#endif
.section .note.GNU-stack,"",@progbits
