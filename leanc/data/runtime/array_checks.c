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
static struct { __CPROVER_size_t slot, size[2]; const char *start[2]; } __CPROVER_lean_c_given[16];
static struct { const char *place, *start[2]; __CPROVER_size_t size[2]; } __CPROVER_lean_c_taken;
void __VERIFIER_array_given(
    __CPROVER_size_t slot, __CPROVER_size_t at, const char *array, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows)
{
__CPROVER_HIDE:;
    at %= 16;
    __CPROVER_lean_c_given[at].slot = slot;
    __CPROVER_lean_c_given[at].start[0] = array;
    __CPROVER_lean_c_given[at].size[0] = size;
    __CPROVER_lean_c_given[at].start[1] = table;
    __CPROVER_lean_c_given[at].size[1] = rows;
}
void __VERIFIER_array_taken(__CPROVER_size_t slot, __CPROVER_size_t at, const char *place)
{
__CPROVER_HIDE:;
    at %= 16;
    _Bool is_given = __CPROVER_lean_c_given[at].slot == slot;
    __CPROVER_lean_c_given[at].slot = 0;
    __CPROVER_lean_c_taken.place = place;
    __CPROVER_lean_c_taken.start[0] = is_given ? __CPROVER_lean_c_given[at].start[0] : 0;
    __CPROVER_lean_c_taken.size[0] = is_given ? __CPROVER_lean_c_given[at].size[0] : 0;
    __CPROVER_lean_c_taken.start[1] = is_given ? __CPROVER_lean_c_given[at].start[1] : 0;
    __CPROVER_lean_c_taken.size[1] = is_given ? __CPROVER_lean_c_given[at].size[1] : 0;
}
const char *__VERIFIER_taken_start(_Bool of_the_table)
{
__CPROVER_HIDE:;
    return __CPROVER_lean_c_taken.start[of_the_table];
}
__CPROVER_size_t __VERIFIER_taken_size(_Bool of_the_table)
{
__CPROVER_HIDE:;
    return __CPROVER_lean_c_taken.size[of_the_table];
}
const char *__VERIFIER_taken_place(void)
{
__CPROVER_HIDE:;
    return __CPROVER_lean_c_taken.place;
}
_Bool __VERIFIER_bytes_fit(const char *place, const char *array, __CPROVER_size_t size, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    return place == 0 || n <= __VERIFIER_room(place, array, size);
}
const char *__VERIFIER_row_at(const char *place, const char *row, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows)
{
__CPROVER_HIDE:;
    if (row == 0) {
        return 0;
    }
    if (table != 0 && __VERIFIER_room(place, table, rows) == 0) {
        return place + 1;
    }
    if (size == rows || __VERIFIER_room(place, row, size) != 0) {
        return row;
    }
    __CPROVER_ssize_t at = ((__CPROVER_ssize_t)__CPROVER_POINTER_OFFSET(place) - (__CPROVER_ssize_t)__CPROVER_POINTER_OFFSET(row)) % (__CPROVER_ssize_t)size;
    return place - (at < 0 ? at + (__CPROVER_ssize_t)size : at);
}
_Bool __VERIFIER_rows_fit(
    const char *place, const char *row, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    const char *start = table == 0 ? row : table, *first = __VERIFIER_row_at(place, row, size, table, rows);
    __CPROVER_size_t end = table == 0 ? __CPROVER_OBJECT_SIZE(row) : rows;
    if (__VERIFIER_bytes_fit(place, first, size, n)) {
        return 1;
    }
    return size != end && __CPROVER_POINTER_OFFSET(first) == __CPROVER_POINTER_OFFSET(place) && n % size == 0 && n <= __VERIFIER_room(place, start, end);
}
_Bool __VERIFIER_element_fits(const char *place, const char *array, const char *table, __CPROVER_size_t rows, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    return array == 0 || n <= __VERIFIER_room(place, table, rows);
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
