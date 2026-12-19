/* Four ASCII indices select the number of visits, array span, address
 * range and whether the increment reaches memory. No startup sweep. */
.global _start
.bss
.balign 4096
table: .skip 1 << 26
result: .skip 24
.set result_size, . - result
params: .skip 8

.section .rodata
.balign 8
updates: .long 65536, 262144
masks: .long (1 << 16) - 1, (1 << 21) - 1, (1 << 24) - 1
.balign 8
targets: .quad loop_read, loop_write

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
    test $0xfefefcfe, %eax
    jnz invalid
    cmp $2, %ah
    ja invalid
    movzbl %al, %edx
    mov updates(,%rdx,4), %edx
    movzbl %ah, %ecx
    mov masks(,%rcx,4), %r9d
    shr $16, %eax
    /* Hot visits use the low sixteenth of the specified word range. */
    movzbl %al, %ecx
    xor $1, %ecx
    shl $2, %ecx
    shr %cl, %r9d
    shr $8, %eax
    mov targets(,%rax,8), %rcx
    lea table(%rip), %r8
    mov $0xcab00d1e, %eax
    xor %r11d, %r11d
    xor %r12d, %r12d
    jmp *%rcx

.macro visits mode
    .p2align 6
loop_\mode:
    imul $1664525, %eax, %eax
    add $1013904223, %eax
    mov %eax, %r10d
    shr $8, %r10d
    and %r9d, %r10d
    add %r10, %r11
    mov (%r8,%r10,4), %edi
    add %rdi, %r12
    add $1, %edi
.ifc \mode,write
    mov %edi, (%r8,%r10,4)
.else
    mov %edi, %r14d
.endif
    sub $1, %edx
    jnz loop_\mode
    jmp finish
.endm

visits read
visits write

finish:
    mov %eax, result(%rip)
    mov (%r8,%r10,4), %edi
    mov %edi, result+4(%rip)
    mov %r11, result+8(%rip)
    mov %r12, result+16(%rip)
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
