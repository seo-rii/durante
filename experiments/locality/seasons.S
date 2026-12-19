/* Slot 0 stays in a subset of lines. Slot 1 visits every line.
 * Build in physical order and traverse both halves at the same PC. */
.set lines, 1 << 18
.set visits, (1 << 19) + 18749
.set scatter, 227769
.set inverse, 48265

.section .rodata
masks: .long 511, 2047, 8191, 32767, 65535, 131071

.bss
request: .skip 4
result: .skip 16
.balign 4096
table: .skip lines * 64

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea request(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $3, %eax
    jne invalid
    movzbl (%rsi), %eax
    cmp $5, %eax
    ja invalid
    movzwl 1(%rsi), %edx
    test $0xfefe, %edx
    jnz invalid
    mov masks(,%rax,4), %r10d
    lea table(%rip), %rsi
    xor %edx, %edx
    xor %edi, %edi

fill:
    /* edx holds the logical ordinal of this physical line. Both
     * successors use the same recurrence with different moduli. */
    imul $1664525, %edx, %eax
    add $1013904223, %eax
    imul $scatter, %eax, %ecx
    and $(lines - 1), %ecx
    lea 1(,%rcx,8), %ecx
    and %r10d, %eax
    imul $scatter, %eax, %eax
    and $(lines - 1), %eax
    shl $3, %eax
    lea 1(%rdx), %r8d
    mov %eax, (%rsi,%rdi)
    mov %r8d, 4(%rsi,%rdi)
    mov %ecx, 8(%rsi,%rdi)
    mov %r8d, 12(%rsi,%rdi)
    add $inverse, %edx
    and $(lines - 1), %edx
    add $64, %edi
    cmp $(lines * 64), %edi
    jb fill
    xor %r11d, %r11d

phase:
    movzbl request+1(%r11), %edi
    mov $visits, %ecx
    xor %ebx, %ebx

visit:
    add 4(%rsi,%rdi,8), %ebx
    mov (%rsi,%rdi,8), %edi
    dec %ecx
    jnz visit

save:
    mov %edi, result(,%r11,8)
    mov %ebx, result+4(,%r11,8)
    inc %r11d
    cmp $2, %r11d
    jne phase

finish:
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
