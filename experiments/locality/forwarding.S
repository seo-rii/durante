/* ASCII bits select storage, spacing, store shape and reload address.
 * All targets and both scratch lines are aligned to avoid split lines. */
.global _start
.bss
.balign 64
area:   .skip 64
result: .skip 64
.set result_size, . - result
params: .skip 8

.section .rodata
.balign 16
seed:    .quad 400001, 700003
step:    .quad 127, 131
targets:                         /* .quad entries emitted by make_loop */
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
    test $0xfefefefe, %eax
    jnz invalid
    /* Pack the low bits of the four bytes into bits 27..24. */
    imul $0x08040201, %eax, %eax
    shr $24, %eax

    and $-64, %rsp
    sub $64, %rsp
    lea area(%rip), %rdi
    movapd seed(%rip), %xmm0
    movapd step(%rip), %xmm2
    pxor %xmm3, %xmm3
    movapd %xmm0, 32(%rsp)
    movapd %xmm0, 32(%rdi)
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    mov $(1 << 20), %ecx
    jmp *targets(,%rax,8)

.macro independent
    add $1, %r8
    add $2, %r9
    add $3, %r10
    add $4, %r11
    add $4, %r8
    add $6, %r9
    add $8, %r10
    add $10, %r11
.endm

.macro make_loop base, spaced, whole, offset
    .pushsection .rodata
    .quad loop\@
    .popsection
    .p2align 6
loop\@:
    paddq %xmm2, %xmm0
.if \whole
    nop
    movapd %xmm0, 16(\base)
.else
    movsd %xmm0, 16(\base)
    movhpd %xmm0, 24(\base)
.endif
.if \spaced
    independent
.endif
    movapd \offset(\base), %xmm1
    paddq %xmm1, %xmm3
.if !\spaced
    independent
.endif
    dec %ecx
    jnz loop\@
    movapd 16(\base), %xmm4
    jmp finish
.endm

.irp base, %rsp, %rdi
    .irp spaced, 0, 1
        .irp whole, 0, 1
            .irp offset, 32, 16
                make_loop \base, \spaced, \whole, \offset
            .endr
        .endr
    .endr
.endr

finish:
    movapd %xmm4, result(%rip)
    movapd %xmm3, result+16(%rip)
    mov %r8, result+32(%rip)
    mov %r9, result+40(%rip)
    mov %r10, result+48(%rip)
    mov %r11, result+56(%rip)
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
