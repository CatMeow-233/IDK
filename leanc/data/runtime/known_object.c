#line 1 "<builtin-library-__VERIFIER_known_object>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer-overflow"
struct __VERIFIER_known_object_text {
    char text[leanc_longest_literal + 1];
};
const void *__VERIFIER_known_object_moved(const void *pointer)
{
__CPROVER_HIDE:;
    unsigned char any_byte;
    return (const char *)pointer + ((any_byte & 1) == 2);
}
const void *__VERIFIER_known_object_same(const void *pointer)
{
__CPROVER_HIDE:;
    return leanc_offsets_are_dropped ? __VERIFIER_known_object_moved(pointer) : pointer;
}
_Bool __VERIFIER_known_object_place(const void *pointer)
{
__CPROVER_HIDE:;
    _Bool same, is_kept;
    char written, kept, *first = same ? (char *)pointer : 0, *second = same ? (char *)pointer : 0;
    const char *moved = __VERIFIER_known_object_moved(second);
    __CPROVER_size_t any, size = __CPROVER_OBJECT_SIZE(pointer), offset = __CPROVER_POINTER_OFFSET(pointer);
    __CPROVER_assume(same);
    if (offset == size) {
        first[-1] = written;
    } else {
        *first = written;
    }
    kept = offset == size ? first[-1] : *first;
    is_kept = moved[offset == size ? -1 : 0] == kept;
    if (leanc_longest_literal != 0 && kept != written) {
        struct __VERIFIER_known_object_text read = *(struct __VERIFIER_known_object_text *)first;
        __CPROVER_assume(offset == size || (any < size - offset && any < sizeof read));
        is_kept = offset < size && read.text[any] == moved[any];
    }
    return pointer == 0 || size == 0 || is_kept;
}
_Bool __VERIFIER_known_object(const void *pointer)
{
__CPROVER_HIDE:;
    _Bool same;
    const char *first = same ? pointer : 0, *second = same ? pointer : 0;
    __CPROVER_size_t size = __CPROVER_OBJECT_SIZE(pointer);
    int at = __CPROVER_POINTER_OFFSET(pointer) == size ? -1 : 0;
    if (!leanc_offsets_are_dropped) {
        return __VERIFIER_known_object_place(pointer);
    }
    __CPROVER_assume(same);
    return pointer == 0 || size == 0 || first[at] == second[at];
}
const void *__VERIFIER_known_object_not_null(const void *pointer)
{
__CPROVER_HIDE:;
    _Bool is_null = pointer == 0;
    if (leanc_null_is_kept) {
        __CPROVER_assume(!is_null);
    } else {
        __CPROVER_assume(pointer != 0);
    }
    return __VERIFIER_known_object_same(pointer);
}
#pragma CPROVER check pop
