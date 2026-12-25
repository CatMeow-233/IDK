#line 1 "<builtin-library-__VERIFIER_bytes_fit>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "signed-overflow"
#pragma CPROVER check disable "conversion"
__CPROVER_size_t __VERIFIER_room(const char *place, const char *array, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    if (array == 0) {
        return ~0ul;
    }
    __CPROVER_size_t at = (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(place) - (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(array);
    return at <= size ? size - at : 0;
}
_Bool __VERIFIER_bytes_fit(const char *place, const char *array, __CPROVER_size_t size, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    return place == 0 || n <= __VERIFIER_room(place, array, size);
}
_Bool __VERIFIER_rows_fit(
    const char *place, const char *row, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    if (place == 0 || n <= __VERIFIER_room(place, row, size)) {
        return 1;
    }
    return place == row && n % size == 0 && n <= __VERIFIER_room(row, table, rows);
}
_Bool __VERIFIER_ends_among_eight(const char *place, __CPROVER_size_t room)
{
__CPROVER_HIDE:;
    return (room > 0 && place[0] == 0) || (room > 1 && place[1] == 0) || (room > 2 && place[2] == 0) || (room > 3 && place[3] == 0) ||
           (room > 4 && place[4] == 0) || (room > 5 && place[5] == 0) || (room > 6 && place[6] == 0) || (room > 7 && place[7] == 0);
}
_Bool __VERIFIER_text_fits(const char *place, const char *array, __CPROVER_size_t size, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_size_t room = __VERIFIER_room(place, array, size);
    if (place == 0 || n <= room || (room != 0 && place[room - 1] == 0)) {
        return 1;
    }
    for (; room != 0; room = room > 8 ? room - 8 : 0) {
        if (__VERIFIER_ends_among_eight(place, room)) {
            return 1;
        }
        place += 8;
    }
    return 0;
}
_Bool __VERIFIER_search_fits(const char *place, const char *array, __CPROVER_size_t size, const char *found)
{
__CPROVER_HIDE:;
    __CPROVER_size_t n = found == 0 ? ~0ul : (__CPROVER_size_t)(__CPROVER_POINTER_OFFSET(found) - __CPROVER_POINTER_OFFSET(place)) + 1;
    return __VERIFIER_text_fits(place, array, size, n);
}
_Bool __VERIFIER_printed_fits(const char *place, const char *array, __CPROVER_size_t size, __CPROVER_size_t length, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    return __VERIFIER_bytes_fit(place, array, size, length < n ? length + 1 : n);
}
_Bool __VERIFIER_comparison_fits(
    const char *left, const char *left_array, __CPROVER_size_t left_size,
    const char *right, const char *right_array, __CPROVER_size_t right_size, __CPROVER_size_t n, _Bool any_case)
{
__CPROVER_HIDE:;
    __CPROVER_size_t room = __VERIFIER_room(left, left_array, left_size), other = __VERIFIER_room(right, right_array, right_size);
    room = other < room ? other : room;
    if (left == 0 || right == 0 || n <= room) {
        return 1;
    }
    if (room != 0 && ((left_array != 0 && left[room - 1] == 0) || (right_array != 0 && right[room - 1] == 0))) {
        return 1;
    }
    for (; room != 0; room--) {
        char one = *left++, two = *right++;
        if (any_case) {
            one = one >= 'A' && one <= 'Z' ? one + ('a' - 'A') : one;
            two = two >= 'A' && two <= 'Z' ? two + ('a' - 'A') : two;
        }
        if (one != two || one == 0) {
            return 1;
        }
    }
    return 0;
}
#pragma CPROVER check pop
