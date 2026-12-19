/* Four ASCII indices select length, operation, unroll count and dependency.
 * Each update occupies four bytes. LEA and IMUL both implement x <- 5*x. */
.global _start
.bss
.balign 8
result: .skip 40
.set result_size, . - result
params: .skip 8

.section .rodata
.balign 8
updates:
    .long 12 * ((1 << 18) + 1), 12 * ((1 << 19) + 5), 12 * ((1 << 21) + 11)
.balign 8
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
    test $0xfefefcfc, %eax
    jnz invalid
    cmp $2, %al
    ja invalid
    movzbl %al, %edx
    mov updates(,%rdx,4), %edx
    /* Index = 4*operation + 2*unroll + dependency. */
    imul $0x040201, %eax, %eax
    shr $24, %eax
    movabs $0xfffffffffffffff1, %r8
    movabs $0x0123456789abcdef, %r9
    movabs $0x8aef36cda19753b9, %r10
    movabs $0x445566778899aabb, %r11
    xor %ecx, %ecx
    jmp *targets(,%rax,8)

.macro update op, reg
.ifc \op,lea
    leaq (\reg,\reg,4), \reg
.else
.ifc \op,imul
    imulq $5, \reg, \reg
.else
.ifc \op,rol
    rolq $7, \reg
.else
    addq $19, \reg
.endif
.endif
.endif
.endm

.macro make_loop op, copies, four
    .pushsection .rodata
    .quad loop\@
    .popsection
    .p2align 6
loop\@:
    .rept \copies
.if \four
        .irp reg, %r8, %r9, %r10, %r11
            update \op, \reg
        .endr
.else
        .rept 4
            update \op, %r8
        .endr
.endif
    .endr
    add $(4 * \copies), %ecx
    cmp %edx, %ecx
    jb loop\@
    jmp finish
.endm

.irp op, add, rol, lea, imul
    .irp copies, 1, 3
        .irp four, 0, 1
            make_loop \op, \copies, \four
        .endr
    .endr
.endr

finish:
    mov %r8, result(%rip)
    mov %r9, result+8(%rip)
    mov %r10, result+16(%rip)
    mov %r11, result+24(%rip)
    mov %rcx, result+32(%rip)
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
