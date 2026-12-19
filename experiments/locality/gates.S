/* The pattern reaches the hot loop as bytes. Packing keeps each
 * complete stdin record small enough for a single pipe write. */
.set visits, 1 << 22
.section .rodata
entries: .quad map_pass, filter_pass
sizes: .long 256, 2048, 16384

.bss
params: .skip 2051
result: .skip 8
.balign 4096
flags: .skip 16384
.skip 64
output: .skip 16384

.text
.global _start
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea params(%rip), %rsi
    mov $2051, %edx
    syscall
    movzbl (%rsi), %ecx
    cmp $2, %ecx
    ja invalid
    movzbl 1(%rsi), %r15d
    cmp $1, %r15d
    ja invalid
    mov sizes(,%rcx,4), %r8d
    mov %r8d, %r9d
    shr $3, %r9d
    sub $2, %eax
    cmp %r9d, %eax
    jne invalid
    mov $visits, %eax
    xor %edx, %edx
    div %r8d
    mov %eax, %r11d
    xor %ecx, %ecx
    lea flags(%rip), %r10

packed:
    movzbl 2(%rsi,%rcx), %eax
    mov $8, %edx
unpack:
    mov %eax, %ebx
    and $1, %ebx
    mov %bl, (%r10)
    inc %r10
    shr %eax
    dec %edx
    jne unpack
    inc %ecx
    cmp %r9d, %ecx
    jne packed

dispatch:
    lea flags(%rip), %rsi
    jmp *entries(,%r15,8)

.macro gate mode
\mode\()_pass:
    lea output(%rip), %rdi
    xor %ecx, %ecx
    jmp \mode

    .p2align 6
\mode:
    cmpb $0, (%rsi,%rcx)
    jne \mode\()_one
\mode\()_zero:
.ifc \mode,map
    movb $0, (%rdi,%rcx)
.endif
    jmp \mode\()_next
\mode\()_one:
.ifc \mode,map
    movb $1, (%rdi,%rcx)
.else
    movb $1, (%rdi)
    inc %rdi
.endif
\mode\()_next:
    inc %ecx
    cmp %r8d, %ecx
    jne \mode
    dec %r11d
    jne \mode\()_pass
    jmp check
.endm
gate map
gate filter

check:
    /* Sum the last output and count its changes from an initial zero.
     * The suffix past the last accepted byte retains its BSS zeros. */
    lea output(%rip), %rdi
    xor %ecx, %ecx
    xor %edx, %edx
    xor %ebx, %ebx
    xor %r12d, %r12d
checksum:
    movzbl (%rdi,%rcx), %eax
    add %eax, %edx
    xor %eax, %ebx
    add %ebx, %r12d
    mov %eax, %ebx
    inc %ecx
    cmp %r8d, %ecx
    jne checksum
finish:
    mov %edx, result(%rip)
    mov %r12d, result+4(%rip)
    mov $1, %eax
    mov $1, %edi
    lea result(%rip), %rsi
    mov $8, %edx
    syscall
    cmp $8, %eax
    jne invalid
    xor %edi, %edi
    mov $60, %eax
    syscall
invalid:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
