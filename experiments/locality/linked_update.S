/* Linux x86-64. Input: operation, log2(nodes), multiplier, increment.
 * The first two words of each 64-byte node are the link and a shadow
 * slot. The remaining bytes separate successive nodes by a cache line. */
.global _start
.bss
.p2align 12
arena:  .skip 64 * CAPACITY
buffer: .skip 64

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea buffer(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    mov (%rsi), %r15d
    cmp $2, %r15d
    ja error
    mov 4(%rsi), %ecx
    lea -10(%rcx), %eax
    cmp $(BITS - 10), %eax
    ja error
    mov 8(%rsi), %r10d
    mov 12(%rsi), %r11d
    mov $1, %r9d
    shl %cl, %r9d
    mov %r9d, %r14d
    shr $7, %r14d
    imul $63, %r14d, %r14d
    dec %r9d
    mov $CAPACITY, %r12d
    shr %cl, %r12d
    mov entries(,%r15,8), %rdx
    lea arena(%rip), %r8
    xor %r13d, %r13d
    xor %ecx, %ecx
    jmp touch

/* Fault in the same writable pages regardless of the active ring size. */
.p2align 5
touch:
    movb $0, 63(%r8,%rcx)
    add $4096, %ecx
    cmp $(64 * CAPACITY), %ecx
    jne touch

/* Rebuild in physical order before each traversal. All cases initialize
 * CAPACITY nodes and visit 63/64 of them in disjoint pairs. */
reset:
    xor %ecx, %ecx
    mov %r8, %rsi
    jmp fill
.p2align 5
fill:
    mov %ecx, %eax
    imul %r10d, %eax
    add %r11d, %eax
    and %r9d, %eax
    shl $6, %eax
    add %r8, %rax
    mov %rax, (%rsi)
    mov %r8, 8(%rsi)
    add $64, %rsi
    inc %ecx
    cmp %ecx, %r9d
    jae fill
    mov %r8, %rbx
    mov %r14d, %ecx
    jmp *%rdx

/* Pop the successor, or copy its replacement to an unused slot.
 * Only reload carries the new pointer through the store. Keep both
 * addresses live at the call. The leaf does no allocator work. */
.macro walk name, offset, source
.p2align 6
\name:
    mov (%rbx), %rdi
    mov (%rdi), %rax
    mov %rax, \offset(%rbx)
    call leaf
    sub %r8, %rdi
    add %rdi, %r13
    mov %rbx, %rsi
    mov \source, %rbx
    dec %ecx
    jne \name
    jmp finish
.endm

walk update, 0, %rax
walk reload, 0, (%rbx)
walk shadow, 8, %rax
leaf:
    ret

/* Output offsets instead of pointers. Check both slots at the first
 * and last visited nodes and at the first untouched node. */
.macro check base, offset
    mov (\base), %rax
    sub %r8, %rax
    mov %rax, buffer+\offset(%rip)
    mov 8(\base), %rax
    sub %r8, %rax
    mov %rax, buffer+\offset+8(%rip)
.endm
finish:
    dec %r12d
    jne reset
    mov %r13, buffer(%rip)
    mov %rbx, %rax
    sub %r8, %rax
    mov %rax, buffer+8(%rip)
    check %r8, 16
    check %rsi, 32
    check %rbx, 48
    mov $1, %eax
    mov $1, %edi
    lea buffer(%rip), %rsi
    mov $64, %edx
    syscall
    cmp $64, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall

.section .rodata
entries:
    .quad update, reload, shadow
.section .note.GNU-stack,"",@progbits
