/* Read the active byte count as a little-endian uint32. Each REP transfers
 * exactly two pages. Only the wrap mask changes between working sets. */
#define PAGE 4096
#define BLOCK (2 * PAGE)
#define OUTPUT (4 * (LIMIT / PAGE))

.global _start
.bss
.balign PAGE
source: .skip LIMIT
target: .skip LIMIT
io: .skip OUTPUT

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea io(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $4, %eax
    jne invalid
    mov io(%rip), %r14d
    cmp $BLOCK, %r14d
    jb invalid
    cmp $LIMIT, %r14d
    ja invalid
    lea -1(%r14), %r15d
    test %r15d, %r14d
    jnz invalid

    /* Fault in both full arrays identically in every run. A copied page
     * carries its one-based page number at both ends. */
    lea source(%rip), %r12
    lea target(%rip), %r13
    xor %edx, %edx
    xor %r8d, %r8d
touch:
    inc %r8d
    mov %r8w, (%r12,%rdx)
    mov %r8w, PAGE-2(%r12,%rdx)
    movw $-1, (%r13,%rdx)
    movw $-1, PAGE-2(%r13,%rdx)
    add $PAGE, %edx
    cmp $LIMIT, %edx
    jne touch

    cld
    mov $0xa5, %eax
    mov $(TOTAL / BLOCK), %r8d
    xor %edx, %edx
bulk:
    lea (%r12,%rdx), %rsi
    lea (%r13,%rdx), %rdi
    mov $BLOCK, %ecx
#if STORE
    rep stosb
#else
    rep movsb
#endif
    add $BLOCK, %edx
    and %r15d, %edx
    dec %r8d
    jne bulk

    /* Include the untouched suffix, whose markers must stay 0xffff. */
    xor %edx, %edx
    lea io(%rip), %rsi
    xor %r8d, %r8d
gather:
    mov (%r13,%rdx), %ax
    mov %ax, (%rsi,%r8,4)
    mov PAGE-2(%r13,%rdx), %ax
    mov %ax, 2(%rsi,%r8,4)
    inc %r8d
    add $PAGE, %edx
    cmp $LIMIT, %edx
    jne gather
    mov $1, %eax
    mov $1, %edi
    mov $OUTPUT, %edx
    syscall
    cmp $OUTPUT, %eax
    jne invalid
    mov $60, %eax
    xor %edi, %edi
    syscall
invalid:
    mov $60, %eax
    mov $1, %edi
    syscall
.section .note.GNU-stack,"",@progbits
