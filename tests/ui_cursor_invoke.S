.text
.global _invoke_cursor_wrapper
.def _invoke_cursor_wrapper
.scl 2
.type 32
.endef
_invoke_cursor_wrapper:
    push %ebp
    mov %esp, %ebp
    flds 16(%ebp)
    mov 12(%ebp), %ecx
    mov 8(%ebp), %eax
    sub $8, %ecx
    mov %ecx, %ebp
    call *%eax
    pop %ebp
    mov 16(%esp), %eax
    test %eax, %eax
    jz 1f
    fstps (%eax)
1:
    ret
