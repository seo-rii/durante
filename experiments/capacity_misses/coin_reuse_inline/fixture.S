/* Both address scratch registers, GPR values, flags, and partial-register
 * widths are checked by normal application instructions after the stores. */
.section .data
sequence: .quad 0,0,1,1,1
buffer: .quad 0,0,0,0
.section .text
.global _start
_start:
    lea sequence(%rip), %r9
    lea buffer(%rip), %r11
    mov %r11, %r8
    xor %ecx, %ecx
    mov $7, %eax
loop:
    mov (%r9,%rcx,8), %rdx
    mov $0x7f, %dil
    add $1, %dil
    pushfq
    pop %r12
    mov %eax, 4(%r11,%rdx,8)
    pushfq
    pop %r13
    jno fail
    js flags_ok
    jmp fail
flags_ok:
    xor %r12, %r13
    test $0x8d5, %r13
    jne fail
    cmp %r8, %r11
    jne fail
    cmp $7, %eax
    jne fail
    stc
    mov %al, (%r11)
    jnc fail
    movl $9, 24(%r11)
    inc %ecx
    cmp $5, %ecx
    jne loop
    lea buffer(%rip), %rax
    mov $0x12345678, %r11d
    cmp %r11d, %r11d
    mov %r11w, 0(%rax)
    jne fail
    cmp $0x12345678, %r11d
    jne fail
    cmp %r8, %rax
    jne fail
    cmpw $0x5678, (%rax)
    jne fail
    xor %edi, %edi
    jmp finish
fail:
    mov $1, %edi
finish:
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
