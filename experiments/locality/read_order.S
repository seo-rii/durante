/* Switch just two consecutive scalar loads. Both versions fill the same
 * cache lines and read the same indices. One bit on stdin selects whether
 * the narrow base moves with the wide one at each chunk boundary. */
.global _start
.bss
.p2align 12
narrow: .skip CHUNKS * CHUNK * NARROW
        .skip 64
wide:   .skip CHUNKS * CHUNK * WIDE
        .skip 64
io:     .skip 24

#if WIDE == 4
#define RESULT %eax
#define VALUE %edx
#define FIRST %ecx
#define SEED movl
#else
#define RESULT %rax
#define VALUE %rdx
#define FIRST %rcx
#define SEED movq
#endif
#if INDEPENDENT
#define STEP -WIDE
#else
#define STEP WIDE
#endif

.macro small
#if NARROW == 1
    movzbl (%rsi,%rcx,1), %edx
#else
    movzwl (%rsi,%rcx,2), %edx
#endif
.endm

.macro large
    mov (%rdi,%rcx,WIDE), RESULT
.endm

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea io(%rip), %rsi
    mov $4, %edx
    syscall
    cmp $4, %eax
    jne error
    mov (%rsi), %r9d
    cmp $1, %r9d
    ja error
    imul $(CHUNK * NARROW), %r9d, %r9d
    lea narrow(%rip), %rsi
    mov %rsi, %rdi
    movabs $0x0101010101010101, %rax
    movabs $0x0001000000000000, %r8
    lea io(%rip), %r11
    jmp fill
.p2align 6
fill:
    /* Each line contains eight copies of a distinct repeating word. */
    .irp off,0,8,16,24,32,40,48,56
    mov %rax, \off(%rdi)
    .endr
    add %r8, %rax
    add $64, %rdi
    cmp %r11, %rdi
    jne fill
    lea wide(%rip), %rdi
    SEED $-1, (%rdi)
    mov $CHUNKS, %r10d
    xor %r12d, %r12d
chunk:
    xor %ecx, %ecx
    jmp inner
.p2align 6
inner:
#if WIDE_FIRST
    large
    small
#else
    small
    large
#endif
    add VALUE, RESULT
#if SELECT
    cmovc VALUE, RESULT
#else
    add $1, RESULT
#endif
    mov RESULT, STEP(%rdi,%rcx,WIDE)
    inc %ecx
    cmp $CHUNK, %ecx
    jne inner

    /* Fold one result per chunk outside the scalar recurrence. The
     * forward store continues across chunk boundaries. A backward
     * store always overwrites a slot whose last read has passed. */
    add %rax, %r12
    add %r9, %rsi
    add $(CHUNK * WIDE), %rdi
    dec %r10d
    jne chunk

    mov wide+STEP(%rip), FIRST
    mov (STEP-WIDE)(%rdi), RESULT
    mov %rcx, io(%rip)
    mov %rax, io+8(%rip)
    mov %r12, io+16(%rip)
    mov $1, %eax
    mov $1, %edi
    lea io(%rip), %rsi
    mov $24, %edx
    syscall
    cmp $24, %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
