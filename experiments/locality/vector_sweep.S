/* Vary the number of adjacent visits per word, stride and capacity
 * without changing the executable. Two dependent qword operations. */
.global _start
.bss
.p2align 12
array:  .skip 4096 * 8
.set result_size, . - array
inc:    .skip 8
dec:    .skip 8
mask:   .skip 4
stride: .skip 4
shift:  .skip 4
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
    lea dec(%rip), %rdx
    mov mask(%rip), %r9d
    mov stride(%rip), %ebx
    mov shift(%rip), %ecx
    mov $16777216, %edi
    jmp advance

.p2align 6
advance:
    mov %edi, %eax
    shr %cl, %eax
    imul %ebx, %eax
    and %r9d, %eax
    js error
update:
    movq (%rsi,%rax,8), %xmm9
    movq (%rdx), %xmm10
    paddq %xmm8, %xmm9
    psubq %xmm10, %xmm9
    movq %xmm9, (%rsi,%rax,8)
    dec %edi
    jnz advance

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
