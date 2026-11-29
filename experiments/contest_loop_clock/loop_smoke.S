.text
.global _start
_start:
    mov $3, %r8d
.outer:
    mov $7, %ecx
.inner:
    dec %ecx
.inner_branch:
    jnz .inner
    dec %r8d
.outer_branch:
    jnz .outer
    mov $2, %ecx
.loop:
    nop
.loop_branch:
    loop .loop
    # The first branch check is entered via an interior address. Subsequent
    # iterations start one instruction earlier and reach the same static site.
    mov $9, %eax
    jmp .middle
.shared:
    nop
.middle:
    dec %eax
.shared_branch:
    jnz .shared

    # An unconditional backward jump and a forward conditional are excluded.
    mov $4, %edx
.forward_check:
    dec %edx
    jz .exit
    jmp .forward_check
.exit:
    mov $60, %eax
    xor %edi, %edi
    syscall
.section .note.GNU-stack,"",@progbits
