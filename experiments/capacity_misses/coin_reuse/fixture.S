.section .data
sequence: .quad 0,0,1,1,1
buffer: .quad 0,0,0,0
.section .text
.global _start
_start:
    lea sequence(%rip), %r9
    lea buffer(%rip), %rsi
    xor %ecx, %ecx
    mov $7, %eax
loop:
    mov (%r9,%rcx,8), %rdx
    mov %eax, 4(%rsi,%rdx,8)
    mov %eax, 4(%rsi)
    movl $9, 24(%rsi)
    inc %ecx
    cmp $5, %ecx
    jne loop
    xor %edi, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
