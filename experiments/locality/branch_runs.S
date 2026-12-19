/* One ELF reads a selector, a byte table, and the same decisions packed
 * low bit first. The harness supplies a regular file, so one read suffices.
 * Report the sums of one-based positions for both outcomes independently. */
.global _start
.bss
.p2align 12
input:  .skip 4096
bytes:  .skip ROWS
bits:   .skip ROWS / 8
output: .skip 16
.set size, output - input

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
    mov $1, %r11d
    cmpb $1, input(%rip)
    ja error
    je use_table
    jmp pass_register
use_table:
    jmp pass_table

.macro run form
pass_\form:
    .ifc \form,register
    lea bits(%rip), %rdi
    .else
    lea bytes(%rip), %rdi
    .endif
    mov $(ROWS / 64), %ebx
    jmp word_\form
    .p2align 5
word_\form:
    .ifc \form,register
    mov (%rdi), %rdx
    add $8, %rdi
    .else
    mov %rdi, %rsi
    add $64, %rdi
    .endif
    mov $64, %ecx
    jmp head_\form
    .p2align 6
head_\form:
    .ifc \form,register
    testb $1, %dl
    .else
    testb $1, (%rsi)
    .endif
    jnz one_\form
    add %r11, %r9
    jmp tail_\form
one_\form:
    add %r11, %r10
    jmp tail_\form
    ud2
tail_\form:
    .ifc \form,register
    shr %rdx
    .else
    inc %rsi
    .endif
    inc %r11
    dec %ecx
    jnz head_\form
    dec %ebx
    jnz word_\form
    dec %r8d
    jnz pass_\form
    jmp done
.endm
run register
run table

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
