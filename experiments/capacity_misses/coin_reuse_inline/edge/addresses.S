.section .data
values: .quad 0,0,-1,-1,0
buffer: .quad 0
.section .text
.global _start
_start:
    lea values(%rip), %rdx
    lea buffer(%rip), %rbx
    xor %ecx,%ecx
    xor %eax,%eax
again:
    mov (%rdx,%rcx,8),%rdi
    mov %eax,(%rbx)
    inc %ecx
    cmp $5,%ecx
    jne again
    xor %edi,%edi
    mov $60,%eax
    syscall
.section .note.GNU-stack,"",@progbits
