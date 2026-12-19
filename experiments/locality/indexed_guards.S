/* Each index selects a table entry, whose sign drives the first guard.
 * The second guard reads registers only. A packed selector stream can
 * change its result without changing either indexed address or the sign.
 * Keep both indices live across both guards. */
.global _start
.bss
.p2align 12
input:     .skip 4096
indices:   .skip 4 * CAPACITY
entries:   .skip 4 * CAPACITY
selectors: .skip ROWS / 8
output:    .skip 32
.set size, output - input

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea input(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov input(%rip), %r15d
    cmp $CAPACITY, %r15d
    jae error
    lea indices(%rip), %r12
    lea entries(%rip), %r13
    mov $ROUNDS, %ebx
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r14d, %r14d
    mov $1, %r11d
pass:
    xor %esi, %esi
    lea selectors(%rip), %rdi
    jmp word
.p2align 5
word:
    mov (%rdi), %rdx
    add $8, %rdi
    mov $64, %ecx
    jmp head
.p2align 6
head:
    movslq (%r12,%rsi,4), %rax
    mov (%r13,%rax,4), %ebp
    test %ebp, %ebp
    js negative
    add %r11, %r8
    jmp guard
negative:
    add %r11, %r9
    jmp guard
    ud2
guard:
    xor %edx, %ebp
    test $1, %bpl
    jnz selected
    add %r11, %r10
    jmp tail
selected:
    add %r11, %r14
    jmp tail
    ud2
tail:
    shr %rdx
    inc %esi
    and %r15d, %esi
    inc %r11
    dec %ecx
    jnz head
    cmp $output, %rdi
    jne word
    dec %ebx
    jnz pass
    mov %r8, output(%rip)
    mov %r9, output+8(%rip)
    mov %r10, output+16(%rip)
    mov %r14, output+24(%rip)
    mov $1, %eax
    mov $1, %edi
    lea output(%rip), %rsi
    mov $32, %edx
    syscall
    cmp $32, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
