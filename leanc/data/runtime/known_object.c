#line 1 "<builtin-library-__VERIFIER_known_object>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer-overflow"
_Bool __VERIFIER_known_object(const void *pointer)
{
__CPROVER_HIDE:;
    _Bool same;
    char written, *first = (char *)pointer, *second = same ? first : first + 1;
    __CPROVER_assume(same);
    *first = written;
    return *first == *second;
}
const void *__VERIFIER_known_object_not_null(const void *pointer)
{
__CPROVER_HIDE:;
    __CPROVER_assume(pointer != 0);
    return pointer;
}
#pragma CPROVER check pop
