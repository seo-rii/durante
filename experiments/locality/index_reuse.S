/* A single executable for both arms. All 32-bit keys come from the
 * registered input. The destination always occupies the same 1 KiB.
 * Select either that table or the adjacent immutable table for reads.
 * Both fit in the same page, at distinct offsets for every key. */
.global _start
.bss
.p2align 12
counters:  .skip KEYS * 4
reference: .skip KEYS * 4
separate:  .skip 4
.p2align 12
keys:      .skip ROWS * 4
limit:
.set size, limit - counters

.text
_start:
    xor %eax, %eax
    xor %edi, %edi
    lea counters(%rip), %rsi
    mov $size, %edx
    syscall
    cmp $size, %eax
    jne error
    mov separate(%rip), %eax
    cmp $1, %eax
    ja error
    imul $(KEYS * 4), %eax, %eax
    lea (%rsi,%rax), %r10
    mov %rsi, %r11
    lea limit(%rip), %r9
    mov $ROUNDS, %r8d
pass:
    lea keys(%rip), %rsi
    jmp visit
.p2align 6
visit:
    mov (%rsi), %eax
    mov (%r10,%rax,4), %edx
    inc %edx
    mov %edx, (%r11,%rax,4)
    add $4, %rsi
    cmp %r9, %rsi
    jne visit
    dec %r8d
    jne pass
    mov $1, %eax
    mov $1, %edi
    mov %r11, %rsi
    mov $(KEYS * 4), %edx
    syscall
    cmp $(KEYS * 4), %eax
    jne error
    xor %edi, %edi
    mov $60, %eax
    syscall
error:
    mov $1, %edi
    mov $60, %eax
    syscall
.section .note.GNU-stack,"",@progbits
