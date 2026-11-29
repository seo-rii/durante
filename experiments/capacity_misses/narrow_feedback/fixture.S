.bss
.align 64
cells: .skip 512
.text
.global _start
_start:
    lea cells(%rip),%rdi
    mov $7,%ecx
    test %ecx,%ecx
    jne .Lfeedback
    ud2
.Lfeedback:
    movzwl (%rdi),%eax
    add $1,%eax
    mov %ax,2(%rdi)
    add $2,%rdi
    dec %ecx
    jne .Lfeedback
    cmpw $7,(%rdi)
    jne .Lbad

    lea cells(%rip),%rdi
    mov $9,%ecx
    mov $1,%esi
    test %ecx,%ecx
    jne .Lflags
    ud2
.Lflags:
    movzwl -2(%rdi,%rsi,2),%eax
    cmp $7,%eax
    mov $1,%eax
    cmova %ecx,%eax
    mov %ax,(%rdi,%rsi,2)
    inc %rsi
    dec %ecx
    jne .Lflags

    lea cells(%rip),%rdi
    mov $5,%ecx
    test %ecx,%ecx
    jne .Ldisjoint
    ud2
.Ldisjoint:
    movzwl (%rdi),%eax
    add $1,%eax
    mov %ax,4(%rdi)
    add $2,%rdi
    dec %ecx
    jne .Ldisjoint
    mov $11,%ecx
    test %ecx,%ecx
    jne .Loverwritten
    ud2
.Loverwritten:
    movzwl (%rdi),%eax
    xor %eax,%eax
    mov %ax,2(%rdi)
    add $2,%rdi
    dec %ecx
    jne .Loverwritten
    mov $3,%ecx
    test %ecx,%ecx
    jne .Lstride
    ud2
.Lstride:
    movzwl (%rdi),%eax
    mov %ax,2(%rdi)
    add $4,%rdi
    dec %ecx
    jne .Lstride
    mov $13,%ecx
    test %ecx,%ecx
    jne .LtwoStores
    ud2
.LtwoStores:
    movzwl (%rdi),%eax
    mov %ax,2(%rdi)
    mov %ax,4(%rdi)
    add $2,%rdi
    dec %ecx
    jne .LtwoStores
    mov $17,%ecx
    test %ecx,%ecx
    jne .Lwide
    ud2
.Lwide:
    mov (%rdi),%eax
    add $1,%eax
    mov %eax,4(%rdi)
    add $4,%rdi
    dec %ecx
    jne .Lwide
    xor %edi,%edi
    jmp .Lexit
.Lbad:
    mov $1,%edi
.Lexit:
    mov $60,%eax
    syscall
.section .note.GNU-stack,"",@progbits
