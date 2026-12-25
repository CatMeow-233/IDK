#line 1 "<builtin-library-__VERIFIER_known_object>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer-overflow"
_Bool __VERIFIER_known_object(const void *pointer)
{
__CPROVER_HIDE:;
    _Bool same;
    const char *first = same ? pointer : 0, *second = same ? pointer : 0;
    __CPROVER_assume(same);
    return pointer == 0 || *first == *second;
}
const void *__VERIFIER_known_object_same(const void *pointer)
{
__CPROVER_HIDE:;
    unsigned char any_byte;
    return (const char *)pointer + (leanc_pointer_bytes_are_copied && (any_byte & 1) == 2);
}
_Bool __VERIFIER_known_object_place(const void *pointer)
{
__CPROVER_HIDE:;
    char written, *place = (char *)pointer;
    if (!__CPROVER_w_ok(pointer, 1)) {
        return __VERIFIER_known_object(pointer);
    }
    *place = written;
    return __VERIFIER_known_object(pointer) && *place == *(const char *)__VERIFIER_known_object_same(pointer);
}
const void *__VERIFIER_known_object_not_null(const void *pointer)
{
__CPROVER_HIDE:;
    __CPROVER_assume(pointer != 0);
    return __VERIFIER_known_object_same(pointer);
}
#pragma CPROVER check pop
