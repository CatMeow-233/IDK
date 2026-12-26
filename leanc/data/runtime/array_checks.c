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
__CPROVER_size_t __VERIFIER_bytes_between(const char *from, const char *to)
{
__CPROVER_HIDE:;
    return (__CPROVER_size_t)(__CPROVER_POINTER_OFFSET(to) - __CPROVER_POINTER_OFFSET(from));
}
const char *__VERIFIER_array_behind(const char *place, const char *array, _Bool steps_back)
{
__CPROVER_HIDE:;
    __CPROVER_ssize_t at = (__CPROVER_ssize_t)__CPROVER_POINTER_OFFSET(place), start = (__CPROVER_ssize_t)__CPROVER_POINTER_OFFSET(array);
    return at < start || (at == start && steps_back) ? 0 : array;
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
    const char *start = table == 0 ? row : table;
    __CPROVER_size_t end = table == 0 ? __CPROVER_OBJECT_SIZE(row) : rows;
    if (size == end || n > __VERIFIER_room(place, start, end)) {
        return 0;
    }
    __CPROVER_size_t at = (__CPROVER_size_t)(__CPROVER_POINTER_OFFSET(place) - __CPROVER_POINTER_OFFSET(start)) % size;
    return n <= size - at || (at == 0 && n % size == 0);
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
    for (__CPROVER_size_t left = size; left != 0; left = left > 8 ? left - 8 : 0) {
        if (__VERIFIER_ends_among_eight(place, room)) {
            return 1;
        }
        place += 8;
        room = room > 8 ? room - 8 : 0;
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
__CPROVER_size_t __VERIFIER_compared_bytes(_Bool is_new, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    static __CPROVER_size_t compared;
    if (is_new) {
        compared = n;
    }
    return compared;
}
#pragma CPROVER check pop
