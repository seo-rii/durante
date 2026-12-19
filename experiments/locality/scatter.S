/* Three ASCII indices select page count, visit count and address form.
 * Keep the table uninitialized and every loop on a 64-byte boundary. */
.global _start
.bss
.balign 4096
table: .skip 1 << 26
result: .skip 24
.set result_size, . - result
params: .skip 4

.section .rodata
.balign 8
masks:
.irp pages,16,64,128,512,2048,16384
    .long 1023 | ((16384 - 16384 / \pages) << 10)
.endr
updates: .long 65536, 262144
targets: .quad loop_indexed, loop_pointer

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $3, %eax
    jne invalid
    mov (%rsi), %eax
    xor $0x303030, %eax
    test $0xfefef8, %eax
    jnz invalid
    cmp $5, %al
    ja invalid
    movzbl %al, %ecx
    mov masks(,%rcx,4), %r9d
    movzbl %ah, %edx
    mov updates(,%rdx,4), %edx
    shr $16, %eax
    mov targets(,%rax,8), %rcx
    lea table(%rip), %r8
    mov $0x6d2b79f5, %eax
    xor %r11d, %r11d
    xor %r12d, %r12d
    jmp *%rcx

.macro visits form
    .p2align 6
loop_\form:
    mov %eax, %ecx
    shl $13, %ecx
    xor %ecx, %eax
    mov %eax, %ecx
    shr $17, %ecx
    xor %ecx, %eax
    mov %eax, %ecx
    shl $5, %ecx
    xor %ecx, %eax
    mov %eax, %r10d
    shr $8, %r10d
    and %r9d, %r10d
    add %r10, %r11
    /* Compute both address representations and erase the unused one.
     * The one used by the load and store survives the back edge. */
    lea (%r8,%r10,4), %r13
.ifc \form,pointer
    xor %r10d, %r10d
    mov (%r13), %edi
.else
    xor %r13d, %r13d
    mov (%r8,%r10,4), %edi
.endif
    add %rdi, %r12
    add $1, %edi
.ifc \form,pointer
    mov %edi, (%r13)
.else
    mov %edi, (%r8,%r10,4)
.endif
    sub $1, %edx
    jnz loop_\form
    jmp finish
.endm

visits indexed
visits pointer

finish:
    mov %eax, result(%rip)
    mov %eax, %r10d
    shr $8, %r10d
    and %r9d, %r10d
    mov (%r8,%r10,4), %edi
    mov %edi, result+4(%rip)
    mov %r11, result+8(%rip)
    mov %r12, result+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $result_size, %edx
    syscall
    cmp $result_size, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
