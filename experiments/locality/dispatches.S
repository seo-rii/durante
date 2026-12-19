/* A tape of three-bit indices selects one of eight handlers.
 * Even the longer packed tape and header fit in a single pipe write. */
.set visits, 1 << 21
.section .rodata
.balign 64
.irp layout,aligned,shifted
.irp group,memory_jump,register_jump,guard_jump,call
\layout\()_\group:
.irp index,0,1,2,3,4,5,6,7
    .quad \layout\()_\group\index
.endr
.endr
.endr
tables:
.irp layout,aligned,shifted
.irp group,memory_jump,register_jump,guard_jump
    .quad \layout\()_\group, \layout\()_call
.endr
.endr
entries:
.rept 2
.irp route,memory,register,guard
    .quad loop_\route\()_jump, loop_\route\()_call
.endr
.endr
sizes: .long 256, 8192
lengths: .long 96, 3072

.bss
params: .skip 3075
result: .skip 16
.balign 4096
tape: .skip 8192

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $3075, %edx
    syscall
    movzbl (%rsi), %ecx
    cmp $1, %ecx
    ja invalid
    movzbl 1(%rsi), %r15d
    cmp $11, %r15d
    ja invalid
    /* Both layouts use the same dispatch PCs. Select only the table
     * of handler addresses, once, after the input syscall. */
    mov tables(,%r15,8), %r11
    mov sizes(,%rcx,4), %r10d
    mov lengths(,%rcx,4), %edx
    sub $2, %eax
    cmp %edx, %eax
    jne invalid
    lea tape(%rip), %rdi
    xor %ecx, %ecx
packed:
    /* The unused high byte of the last word lies in the spare input byte. */
    mov 2(%rsi,%rcx), %eax
    mov $8, %ebx
unpack:
    mov %eax, %r8d
    and $7, %r8d
    mov %r8b, (%rdi)
    inc %rdi
    shr $3, %eax
    dec %ebx
    jne unpack
    add $3, %ecx
    cmp %edx, %ecx
    jne packed
dispatch:
    lea tape(%rip), %rsi
    dec %r10d
    xor %ecx, %ecx
    xor %r8d, %r8d
    xor %r9d, %r9d
    mov $visits, %edx
    jmp *entries(,%r15,8)

.macro run route, form, op
    .p2align 6
loop_\route\()_\form:
    movzbl (%rsi,%rcx), %eax
.ifc \route,guard
    /* Each three-bit index passes. The target load starts a new block. */
    cmp $7, %eax
    ja invalid
.endif
.ifc \route,memory
    \op *(%r11,%rax,8)
.else
    mov (%r11,%rax,8), %rax
    \op *%rax
.endif
next_\route\()_\form:
    inc %ecx
    and %r10d, %ecx
    sub $1, %edx
    jne loop_\route\()_\form
    jmp finish
.endm
.irp route,memory,register,guard
    run \route, jump, jmp
    run \route, call, call
.endr

/* These bytes are never executed. Shifted entries occupy offsets 0..7
 * in consecutive 32-byte slots, aligned entries start on 16-byte slots. */
.macro place layout, index
.ifc \layout,shifted
    .p2align 5
.if \index
    .skip \index
.endif
.else
    .p2align 4
.endif
.endm

/* The first total checks target frequencies. The sum of prefix totals
 * also depends on their order. Both accumulate across the entire run. */
.irp layout,aligned,shifted
.irp group,memory_jump,register_jump,guard_jump
.irp index,0,1,2,3,4,5,6,7
    place \layout, \index
\layout\()_\group\index:
    add $(\index+1), %r8
    add %r8, %r9
    jmp next_\group
.endr
.endr
.irp index,0,1,2,3,4,5,6,7
    place \layout, \index
\layout\()_call\index:
    add $(\index+1), %r8
    add %r8, %r9
    ret
.endr
.endr

finish:
    mov %r8, result(%rip)
    mov %r9, result+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
