/* A regular input file contains a selector page and ROWS byte flags.
 * All six paths sum the same weights (1, 7, 13, ...) by outcome.
 * No load other than the flag and no stores occur in the hot loops. */
.global _start
.bss
.p2align 12
input:  .skip 4096
flags:  .skip ROWS
output: .skip 16
.set size, output - input
.section .rodata
entries:
    .quad pass_fork, pass_fall, pass_sub, pass_bridge, pass_long, pass_mask

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    movzbl input(%rip), %eax
    cmp $5, %eax
    ja error
    jmp *entries(,%rax,8)

.macro arm form, dest
    .ifc \form,long
    .rept 6
    inc %r11
    .endr
    lea -5(%r11,\dest), \dest
    .else
    lea 1(%r11,\dest), \dest
    .endif
    jmp join_\form
.endm

.macro run form
pass_\form:
    lea flags(%rip), %rsi
    lea output(%rip), %rdi
    jmp head_\form
    .p2align 6
head_\form:
    .ifc \form,mask
    /* Resolve the borrow without a data-dependent control transfer. */
    xor %eax, %eax
    subb (%rsi), %al
    sbb %rax, %rax
    lea 1(%r11), %rdx
    and %rdx, %rax
    add %rax, %r10
    sub %rax, %rdx
    add %rdx, %r9
    jmp join_\form
    ud2
    .else
    .ifc \form,sub
    xor %eax, %eax
    subb (%rsi), %al
    jc one_\form
    .else
    cmpb $0, (%rsi)
    jne one_\form
    .endif
    arm \form, %r9
one_\form:
    .ifc \form,fall
    /* The taken arm falls into the latch in the same basic block. */
    add %r11, %r10
    inc %r10
    .else
    arm \form, %r10
    ud2
    .endif
    .endif
join_\form:
    .ifnc \form,long
    add $6, %r11
    .endif
    .ifc \form,bridge
    jmp tail_\form
    ud2
    .endif
tail_\form:
    inc %rsi
    cmp %rdi, %rsi
    jne head_\form
    dec %r8d
    jne pass_\form
    jmp done
.endm
run fork
run fall
run sub
run bridge
run long
run mask

done:
    mov %r9, output(%rip)
    mov %r10, output+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
