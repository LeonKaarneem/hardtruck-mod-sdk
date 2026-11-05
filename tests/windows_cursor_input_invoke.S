.section .text
.global _invoke_wrapper
_invoke_wrapper:
    push %ebp
    mov %esp, %ebp
    push %ebx
    push %esi
    push %edi
    mov 16(%ebp), %esi
    mov 12(%ebp), %ecx
    mov 8(%ebp), %eax
    mov %esp, _entry_esp
    mov $0x13579bdf, %ebx
    call *%eax
    mov %eax, 0(%esi)
    mov %ebx, 4(%esi)
    mov %esp, %edx
    sub _entry_esp, %edx
    mov %edx, 8(%esi)
    pop %edi
    pop %esi
    pop %ebx
    pop %ebp
    ret

.global _invoke_general
_invoke_general:
    push %ebp
    mov %esp, %ebp
    push %ebx
    push %esi
    push %edi
    mov 24(%ebp), %esi
    mov 12(%ebp), %ecx
    mov 8(%ebp), %eax
    mov 16(%ebp), %edx
    mov $0x13579bdf, %ebx
    mov %esp, _entry_esp
    push $_general_invoked
    push 20(%ebp)
    push %edx
    jmp *%eax
_general_invoked:
    mov %eax, 0(%esi)
    mov %ebx, 4(%esi)
    mov %esp, %edx
    sub _entry_esp, %edx
    mov %edx, 8(%esi)
    pop %edi
    pop %esi
    pop %ebx
    pop %ebp
    ret

.section .bss
.align 4
_entry_esp:
    .space 4
