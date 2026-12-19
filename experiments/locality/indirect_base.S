/* Linux x86-64. Read four u32s: kernel, table mask, multiplier, xor mask.
 * Always write all CAPACITY slots, even for the small active footprint. */
.global _start
.text
_start:
    xor %eax,%eax
    xor %edi,%edi
    lea input(%rip),%rsi
    mov $16,%edx
    syscall
    cmp $16,%eax
    jne error
    mov (%rsi),%ebx
    cmp $3,%ebx
    ja error
    mov 4(%rsi),%r13d
    cmp $CAPACITY,%r13d
    jae error
    mov 8(%rsi),%r12d
    mov 12(%rsi),%r14d
    lea table(%rip),%rdi
    lea slot(%rip),%r8
    mov %rdi,(%r8)
    xor %ecx,%ecx
    jmp fill

.p2align 5
fill:
    mov %ecx,%eax
    xor %r13d,%eax
    mov %eax,(%rdi,%rcx,4)
    inc %ecx
    cmp $CAPACITY,%ecx
    jne fill
    xor %r9d,%r9d
    xor %r10d,%r10d
    xor %r11d,%r11d
    jmp *entries(,%rbx,8)

/* Both orders use a permutation of the active table. Keep index
 * generation separate so each sampled lookup begins with a pointer
 * load and a sign extension, with identical input registers. */
.macro run form, first32, first64
.p2align 5
next_\form:
    mov %r11d,%ecx
    imul %r12d,%ecx
    and %r13d,%ecx
    mov %ecx,%eax
    shr $5,%eax
    and %r14d,%eax
    xor %eax,%ecx
    mov %r13d,%edx
    jmp lookup_\form

.p2align 5
lookup_\form:
    mov (%r8),%rdi
    movslq %ecx,%rsi
    mov (%rdi,%rsi,4),\first32
    /* table[i] = mask - i in the active range. Recover i by arithmetic
     * or a second dependent read. Accumulate every mismatch. */
.ifc \form,second
    mov (%rdi,%rax,4),%edx
.else
    sub \first32,%edx
.endif
    add \first64,%r9
    xor %ecx,%edx
    or %rdx,%r10
    inc %r11d
    cmp $VISITS,%r11d
    jne next_\form
    jmp done
.endm

run keep,%eax,%rax
run base,%edi,%rdi
run index,%esi,%rsi
run second,%eax,%rax

done:
    mov %r9,output(%rip)
    mov %r10,output+8(%rip)
    mov %rcx,output+16(%rip)
    mov $1,%eax
    mov $1,%edi
    lea output(%rip),%rsi
    mov $24,%edx
    syscall
    cmp $24,%eax
    jne error
    xor %edi,%edi
    mov $60,%eax
    syscall
error:
    mov $1,%edi
    mov $60,%eax
    syscall

.section .rodata
entries:
    .quad next_keep,next_base,next_index,next_second
.bss
.p2align 12
table:
    .skip CAPACITY*4
slot:
    .skip 8
input:
    .skip 16
output:
    .skip 24
.section .note.GNU-stack,"",@progbits
