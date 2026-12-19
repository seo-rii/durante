/* Alternate between a ring and a single word on a separate page.
 * The countdown selects the destination without changing control flow. */
.global _start
.bss
.p2align 12
array:   .skip 513 * 8
.set result_size, . - array
inc:     .skip 8
dec:     .skip 8
mask:    .skip 4
chunk:   .skip 4
flip:    .skip 4
.set size, . - array

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea array(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    movq inc(%rip), %xmm8
    lea dec(%rip), %r8
    mov mask(%rip), %ebx
    mov chunk(%rip), %ecx
    mov flip(%rip), %r10d
    mov $512, %r9d
    mov $16777215, %edi
    jmp advance

.p2align 6
advance:
    mov %edi, %eax
    and %ebx, %eax
    mov %edi, %edx
    xor %r10d, %edx
    test %ecx, %edx
    cmovnz %r9d, %eax
    test %eax, %eax
    js error
update:
    movq (%rsi,%rax,8), %xmm9
    movq (%r8), %xmm10
    paddq %xmm8, %xmm9
    psubq %xmm10, %xmm9
    movq %xmm9, (%rsi,%rax,8)
    dec %edi
    jns advance

    mov $1, %eax
    mov $1, %edi
    mov $result_size, %edx
    syscall
    cmp $result_size, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
