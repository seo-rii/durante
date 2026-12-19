/* Every row supplies the offset and comparison key. Spacing and
 * outcomes change independently, with two equal-length arms. */
.global _start
.bss
.p2align 12
offsets: .skip 8 * ROWS
arena: .skip 4096 * PAGES

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea offsets(%rip), %rsi
    mov $(8 * ROWS), %edx
    syscall
    cmp $(8 * ROWS), %eax
    jne error
    lea arena(%rip), %rbx
    mov %rbx, %rdx
    xor %ecx, %ecx
fill:
    mov %ecx, (%rdx)
    add $4096, %rdx
    inc %ecx
    cmp $PAGES, %ecx
    jb fill
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    mov $1, %r10d
    xor %r11d, %r11d
pass:
    lea offsets(%rip), %rsi
    jmp key
.p2align 6
key:
    mov (%rsi), %rax
    mov %rax, %rdx
    and $(4096 * (PAGES - 1)), %eax
    shr $32, %rdx
    jmp probe
.p2align 5
probe:
    add %rbx, %rax
    cmp %edx, (%rax)
    jne other
    add %r10, %r9
    jmp next
other:
    add %r10, %r11
    jmp next
    ud2
.p2align 5
next:
    inc %r10
    add $8, %rsi
    cmp %rbx, %rsi
    jne key
    dec %r8d
    jne pass
    mov %r9, offsets(%rip)
    mov %r11, offsets+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea offsets(%rip), %rsi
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
