/* One 16 MiB allocation and one sequential array of 32,768 keys.
 * Four ASCII digits select target extent, scans, order and threshold. */
.set count, 32768
.bss
.balign 4096
table: .skip 1 << 24
keys: .skip count * 4
key_end:
result: .skip 32
.set result_size, . - result
params: .skip 5

.section .rodata
.balign 4
strides: .long 1, 16, 128
passes: .long 16, 64
thresholds: .long 0xffffffff, 0x7fffffff

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $5, %edx
    syscall
    cmp $4, %eax
    jne invalid
    mov (%rsi), %eax
    xor $0x30303030, %eax
    test $0xfefefefc, %eax
    jnz invalid
    cmp $2, %al
    ja invalid
    movzbl %al, %edx
    mov strides(,%rdx,4), %r9d
    lea -1(%r9), %r10d
    movzbl %ah, %edx
    mov passes(,%rdx,4), %r15d
    shr $16, %eax
    mov %eax, %r8d
    and $1, %r8d
    neg %r8d
    shr $8, %eax
    mov thresholds(,%rax,4), %ecx
    lea table(%rip), %rsi
    mov %rsi, %rdi
    pxor %xmm0, %xmm0
fill:
    movdqa %xmm0, (%rdi)
    movdqa %xmm0, 16(%rdi)
    movdqa %xmm0, 32(%rdi)
    movdqa %xmm0, 48(%rdi)
    add $64, %rdi
    cmp $keys, %rdi
    jne fill

initialize:
    xor %ebx, %ebx
    xor %r11d, %r11d
    mov $0xc001d00d, %r12d
generate:
    /* Compose two odd multiplications with an invertible xor shift
     * modulo 2^15. The mask selects either this permutation or i. */
    imul $0x4453, %ebx, %eax
    and $32767, %eax
    mov %eax, %edx
    shr $7, %edx
    xor %edx, %eax
    imul $0x345b, %eax, %eax
    and $32767, %eax
    xor %ebx, %eax
    and %r8d, %eax
    xor %ebx, %eax

    /* Each cell has one target. Dither the offset within wider cells. */
    imul $0x9e3779b9, %eax, %edx
    shr $16, %edx
    and %r10d, %edx
    imul %r9d, %eax
    add %edx, %eax
    mov %eax, keys(,%rbx,4)
    mov %rax, %rdi
    imul %rbx, %rdi
    add %rdi, %r11

    /* The word at position i depends on i alone. All six address
     * layouts therefore feed the same sequence to the comparison. */
    mov %r12d, %edx
    shl $13, %edx
    xor %edx, %r12d
    mov %r12d, %edx
    shr $17, %edx
    xor %edx, %r12d
    mov %r12d, %edx
    shl $5, %edx
    xor %edx, %r12d
    mov %r12d, (%rsi,%rax,4)
    inc %ebx
    cmp $count, %ebx
    jne generate

begin:
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r12d, %r12d
    xor %r13d, %r13d
scan:
    lea keys(%rip), %rdi
    jmp lookup

    .p2align 6
lookup:
    mov (%rdi), %eax
    cmp (%rsi,%rax,4), %ecx
    jb above
below:
    add %rax, %r12
    inc %r8d
    jmp advance
above:
    add %rax, %r13
    inc %r9d
    jmp advance
    ud2
advance:
    add $4, %rdi
    cmp $key_end, %rdi
    jne lookup
    dec %r15d
    jne scan

finish:
    mov %r11, result(%rip)
    mov %r12, result+8(%rip)
    mov %r13, result+16(%rip)
    mov %r8d, result+24(%rip)
    mov %r9d, result+28(%rip)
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
