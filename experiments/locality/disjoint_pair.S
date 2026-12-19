/* Compare a word selected by the next index with the next word of a
 * disjoint, dense array. Only the order of the two MOVs changes
 * within each addressing mode. */
.global _start
.bss
.p2align 12
offsets: .skip 4 * ROWS
arena:   .skip 64 * ROWS
dense:   .skip 8 * ROWS

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea offsets(%rip), %rsi
    mov $(4 * ROWS), %edx
    syscall
    cmp $(4 * ROWS), %eax
    jne error
    lea arena(%rip), %rbx
    lea dense(%rip), %r13
    xor %ecx, %ecx
    jmp fill

.p2align 5
fill:
    andl $(64 * (ROWS - 1)), (%rsi,%rcx,4)
    /* Even lines fall below every dense word, odd lines above. */
    mov %ecx, %eax
    and $1, %eax
    imul $(2 * ROWS), %eax
    add %ecx, %eax
    mov %rax, (%rbx)
    lea ROWS(%rcx), %edx
    mov %rdx, (%r13,%rcx,8)
    add $64, %rbx
    inc %ecx
    cmp $ROWS, %ecx
    jb fill

    lea arena(%rip), %r12
    mov $ROUNDS, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    mov $1, %r11d
pass:
    lea offsets(%rip), %rsi
#if COMPUTED
    xor %edi, %edi
#else
    mov %r13, %rdi
#endif
    jmp key
.p2align 6
key:
    mov (%rsi), %ebx
#if COMPUTED
    shr $3, %ebx
#else
    add %r12, %rbx
#endif
    jmp pair
.p2align 5
pair:
#if COMPUTED
    lea (%r12,%rbx,8), %r14
    lea (%r13,%rdi,8), %r15
#define TARGET (%r14)
#define DENSE (%r15)
#else
#define TARGET (%rbx)
#define DENSE (%rdi)
#endif
#if DENSE_FIRST
    mov DENSE, %rdx
    mov TARGET, %rax
#else
    mov TARGET, %rax
    mov DENSE, %rdx
#endif
    cmp %rdx, %rax
    ja odd
    add %rdx, %rax
    imul %r11, %rax
    add %rax, %r9
    jmp next
odd:
    add %rdx, %rax
    imul %r11, %rax
    add %rax, %r10
    jmp next
    ud2
next:
    inc %r11
    add $4, %rsi
#if COMPUTED
    inc %rdi
#else
    add $8, %rdi
#endif
    cmp %r12, %rsi
    jne key
    dec %r8d
    jne pass

    mov %r9, offsets(%rip)
    mov %r10, offsets+8(%rip)
    mov $1, %eax
    mov $1, %edi
    lea offsets(%rip), %rsi
    mov $16, %edx
    syscall
    cmp $16, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
