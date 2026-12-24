#line 1 "<builtin-library-__VERIFIER_leanc_known_object>"
_Bool __VERIFIER_leanc_known_object(const void *pointer)
{
__CPROVER_HIDE:;
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
    const char *first = pointer, *second = pointer;
    return *first == *second;
#pragma CPROVER check pop
}
