/* Hold the carried chain fixed while adding work on eight other registers. */
.set iterations, 1 << 22
.section .rodata
targets:

.bss
.balign 8
result: .skip 80
params: .skip 4

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $3, %eax
    jne invalid
    mov (%rsi), %edi
    cmp $6, %dil
    ja invalid
    test $0xfefe00, %edi
    jne invalid
    /* Top byte becomes 4*work + 2*chain + copy. */
    imul $0x04020100, %edi, %edi
    shr $24, %edi
    mov $-143, %rax
    mov $iterations, %ecx
.irp lane, 8, 9, 10, 11, 12, 13, 14, 15
    xor %r\lane\()d, %r\lane\()d
.endr
    jmp *targets(,%rdi,8)

.macro body work, chain, copy
    .pushsection .rodata
    .quad loop_\work\()_\chain\()_\copy
    .popsection
    .p2align 8
loop_\work\()_\chain\()_\copy:
    lea 3(%rax), %rdx
    \chain $5, %rdx
    add $7, %rdx
    \chain $11, %rdx
    add $13, %rdx
.ifc \copy,mov
    mov %rdx, %rax
.else
    lea (%rdx), %rax
.endif
    .set delta, 1
    .rept 4
        .irp lane, 8, 9, 10, 11, 12, 13, 14, 15
            .if delta <= \work
                add $delta, %r\lane
            .endif
            .set delta, delta + 1
        .endr
    .endr
    dec %ecx
    /* Keep the branch width fixed even as the loop grows past 128 bytes. */
    {disp32} jne loop_\work\()_\chain\()_\copy
    jmp finish
.endm

.irp work, 0, 4, 8, 12, 16, 24, 32
    .irp chain, add, imul
        .irp copy, mov, lea
            body \work, \chain, \copy
        .endr
    .endr
.endr

finish:
    mov %rax, result(%rip)
.irp lane, 8, 9, 10, 11, 12, 13, 14, 15
    mov %r\lane, result+8*(\lane-7)(%rip)
    add %r\lane, %rax
.endr
    mov %rax, result+72(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $80, %edx
    syscall
    cmp $80, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
