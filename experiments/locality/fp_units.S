/* Input is format (0..3), family, dependency and operation (0..1).
 * Keep each pair of arithmetic instructions at the same offset. */
.global _start
.bss
.balign 16
result: .skip 72
.set result_size, . - result
params: .skip 8

.section .rodata
.balign 16
single:
    .float 2.25, 2.3125, 2.375, 2.4375
    .float 2.5, 2.5625, 2.625, 2.6875
    .float 2.75, 2.8125, 2.875, 2.9375
    .float 3, 3.0625, 3.125, 3.1875
    .float 1.125, 1.1875, 1.3125, 1.4375
    .long 0x400000, 0x400000, 0x400000, 0x400000
    .float 1.625, 1.625, 1.625, 1.625
    .float 0.625, 0.625, 0.625, 0.625
    .float 0.5625, 0.5625, 0.5625, 0.5625
double:
    .double 2.25, 2.3125
    .double 2.5, 2.5625
    .double 2.75, 2.8125
    .double 3, 3.0625
    .double 1.125, 1.1875
    .quad 0x8000000000000, 0x8000000000000
    .double 1.625, 1.625
    .double 0.625, 0.625
    .double 0.5625, 0.5625
targets:
.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    mov (%rsi), %eax
    xor $0x30303030, %eax
    test $0xfefefefc, %eax
    jnz invalid
    imul $0x08040201, %eax, %eax
    shr $24, %eax

    lea single(%rip), %rsi
    lea double(%rip), %rdi
    test $8, %eax
    cmovnz %rdi, %rsi
    movapd (%rsi), %xmm0
    movapd 16(%rsi), %xmm1
    movapd 32(%rsi), %xmm2
    movapd 48(%rsi), %xmm3
    movapd 64(%rsi), %xmm5
    movapd 80(%rsi), %xmm7
    movapd 96(%rsi), %xmm6
    mov %eax, %edx
    and $4, %edx
    shl $2, %edx
    movapd 112(%rsi,%rdx), %xmm4
    xor %r8d, %r8d
    mov $((1 << 20) + 1), %ecx
    jmp *targets(,%rax,8)

.macro update suffix, family, special, reg
.if !\special
    mul\suffix %xmm4, \reg
.elseif \family
    sqrt\suffix \reg, \reg
.else
    div\suffix %xmm6, \reg
.endif
    add\suffix %xmm5, \reg
.endm

.macro make_loop suffix, family, four, special
    .pushsection .rodata
    .quad loop\@
    .popsection
    .p2align 6
loop\@:
.if \four
    .irp reg, %xmm0, %xmm1, %xmm2, %xmm3
        update \suffix, \family, \special, \reg
    .endr
.else
    .rept 4
        update \suffix, \family, \special, %xmm0
    .endr
.endif
    xorps %xmm7, %xmm5
    add %rcx, %r8
    dec %ecx
    jnz loop\@
    jmp finish
.endm

.irp suffix, ss, sd, ps, pd
    .irp family, 0, 1
        .irp four, 0, 1
            .irp special, 0, 1
                make_loop \suffix, \family, \four, \special
            .endr
        .endr
    .endr
.endr

finish:
    movapd %xmm0, result(%rip)
    movapd %xmm1, result+16(%rip)
    movapd %xmm2, result+32(%rip)
    movapd %xmm3, result+48(%rip)
    mov %r8, result+64(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $result_size, %edx
    syscall
    cmp $result_size, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
