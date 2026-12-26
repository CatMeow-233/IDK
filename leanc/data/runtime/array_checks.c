#line 1 "<builtin-library-__VERIFIER_bytes_fit>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "signed-overflow"
#pragma CPROVER check disable "conversion"
_Bool __VERIFIER_is_lost(__CPROVER_size_t size)
{
__CPROVER_HIDE:;
    return size == ~0ul;
}
__CPROVER_size_t __VERIFIER_room(const char *place, const char *array, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    if (array == 0 || __VERIFIER_is_lost(size)) {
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
static struct {
    const char *start[2];
    __CPROVER_size_t size[2], object, first, length, place, kind;
    _Bool is_outside, is_certain, is_entered, may_start_a_struct;
} __CPROVER_lean_c_stored;
static struct { __CPROVER_size_t object, place; _Bool is_chosen, is_in_an_array; } __CPROVER_lean_c_sought;
static __CPROVER_size_t __CPROVER_lean_c_longest;
void __VERIFIER_length_noted(__CPROVER_size_t size)
{
__CPROVER_HIDE:;
    if (size > __CPROVER_lean_c_longest && !__VERIFIER_is_lost(size)) {
        __CPROVER_lean_c_longest = size;
    }
}
void __VERIFIER_pointer_taken(__CPROVER_size_t slot, __CPROVER_size_t at, const char *place)
{
__CPROVER_HIDE:;
    _Bool is_given = __CPROVER_lean_c_given[at % 16].slot == slot;
    __VERIFIER_array_taken(slot, at, place);
    if (!is_given) {
        __CPROVER_lean_c_taken.start[0] = __CPROVER_lean_c_taken.start[1] = place;
        __CPROVER_lean_c_taken.size[0] = __CPROVER_lean_c_taken.size[1] = ~0ul;
    }
}
_Bool __VERIFIER_is_of_the_kind(__CPROVER_size_t place, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    if (kind == 1 || kind == __CPROVER_lean_c_stored.kind) {
        return 1;
    }
    return (kind == 0 || __CPROVER_lean_c_stored.kind == 0) && !(place == 0 && __CPROVER_lean_c_stored.may_start_a_struct);
}
_Bool __VERIFIER_is_certainly_outside(void)
{
__CPROVER_HIDE:;
    _Bool is_the_end = __CPROVER_lean_c_stored.length != 0 && __CPROVER_lean_c_stored.place == __CPROVER_lean_c_stored.length;
    _Bool is_sought = __CPROVER_lean_c_stored.object == __CPROVER_lean_c_sought.object &&
                      __CPROVER_lean_c_stored.first + __CPROVER_lean_c_stored.place == __CPROVER_lean_c_sought.place;
    return __CPROVER_lean_c_stored.is_certain && !__CPROVER_lean_c_stored.is_entered && (!is_the_end || (is_sought && !__CPROVER_lean_c_sought.is_in_an_array));
}
_Bool __VERIFIER_is_stored(const char *pointer, __CPROVER_size_t kind, _Bool may_be_the_end)
{
__CPROVER_HIDE:;
    __CPROVER_size_t place = (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(pointer) - __CPROVER_lean_c_stored.first;
    if (__CPROVER_POINTER_OBJECT(pointer) != __CPROVER_lean_c_stored.object || !__VERIFIER_is_of_the_kind(place, kind)) {
        return 0;
    }
    if (place < __CPROVER_lean_c_stored.length) {
        return 1;
    }
    return __CPROVER_lean_c_stored.is_outside && place == __CPROVER_lean_c_stored.place &&
           (may_be_the_end || __VERIFIER_is_certainly_outside());
}
void __VERIFIER_array_found(
    const char *array, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows, __CPROVER_size_t kind, _Bool may_be_the_end)
{
__CPROVER_HIDE:;
    _Bool is_lost = __VERIFIER_is_lost(size), is_stored = is_lost && __VERIFIER_is_stored(array, kind, may_be_the_end);
    _Bool has_no_table = __VERIFIER_is_lost(rows);
    __VERIFIER_length_noted(size);
    __CPROVER_lean_c_taken.start[0] = is_stored ? __CPROVER_lean_c_stored.start[0] : is_lost ? 0 : array;
    __CPROVER_lean_c_taken.size[0] = is_stored ? __CPROVER_lean_c_stored.size[0] : is_lost ? 0 : size;
    __CPROVER_lean_c_taken.start[1] = is_stored ? __CPROVER_lean_c_stored.start[1] : has_no_table ? 0 : table;
    __CPROVER_lean_c_taken.size[1] = is_stored ? __CPROVER_lean_c_stored.size[1] : has_no_table ? 0 : rows;
}
void __VERIFIER_array_seen(const char *start, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    __CPROVER_size_t object, place, first = __CPROVER_POINTER_OFFSET(start);
    if (!__CPROVER_lean_c_sought.is_chosen) {
        __CPROVER_lean_c_sought.object = object;
        __CPROVER_lean_c_sought.place = place;
        __CPROVER_lean_c_sought.is_chosen = 1;
    }
    if (__CPROVER_POINTER_OBJECT(start) == __CPROVER_lean_c_sought.object && __CPROVER_lean_c_sought.place - first < size) {
        __CPROVER_lean_c_sought.is_in_an_array = 1;
    }
}
void __VERIFIER_pointer_seen(const char *pointer, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    __CPROVER_size_t place = (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(pointer) - __CPROVER_lean_c_stored.first;
    __VERIFIER_array_seen(pointer, 1);
    if (kind < 2 && __CPROVER_POINTER_OBJECT(pointer) == __CPROVER_lean_c_stored.object && place < __CPROVER_lean_c_stored.length) {
        __CPROVER_lean_c_stored.is_entered = 1;
    }
}
void __VERIFIER_pointer_moved(const char *from, const char *to, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    _Bool is_chosen;
    __CPROVER_size_t place = (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(to) - __CPROVER_lean_c_stored.first;
    __CPROVER_size_t before = (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(from) - __CPROVER_lean_c_stored.first;
    _Bool was_inside = before < __CPROVER_lean_c_stored.length;
    _Bool was_outside = __CPROVER_lean_c_stored.is_outside && before == __CPROVER_lean_c_stored.place;
    if (__CPROVER_POINTER_OBJECT(from) != __CPROVER_lean_c_stored.object || !(was_inside || was_outside) ||
        !__VERIFIER_is_of_the_kind(before, kind == 0 ? 1 : kind)) {
        __VERIFIER_pointer_seen(to, kind);
        return;
    }
    _Bool is_certain = __VERIFIER_is_of_the_kind(before, kind == 1 ? 0 : kind);
    if (place < __CPROVER_lean_c_stored.length) {
        __CPROVER_lean_c_stored.is_entered = __CPROVER_lean_c_stored.is_entered || !is_certain;
    } else if (is_chosen || !__CPROVER_lean_c_stored.is_outside) {
        __CPROVER_lean_c_stored.is_certain = is_certain && (was_inside || __VERIFIER_is_certainly_outside());
        __CPROVER_lean_c_stored.is_outside = 1;
        __CPROVER_lean_c_stored.place = place;
    }
}
void __VERIFIER_array_stored(
    const char *place, const char *array, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows, __CPROVER_size_t kind,
    _Bool may_start_a_struct)
{
__CPROVER_HIDE:;
    _Bool is_chosen, has_a_table = table != 0 && !__VERIFIER_is_lost(rows);
    if (__VERIFIER_is_lost(size)) {
        __VERIFIER_pointer_moved(array, place, kind);
        return;
    }
    if (array == 0) {
        __VERIFIER_pointer_seen(place, kind);
        return;
    }
    __VERIFIER_length_noted(size);
    __VERIFIER_array_seen(has_a_table ? table : array, has_a_table ? rows : size);
    if (is_chosen || __CPROVER_lean_c_stored.object == 0) {
        const char *start = has_a_table ? table : array;
        __CPROVER_lean_c_stored.start[0] = array;
        __CPROVER_lean_c_stored.size[0] = size;
        __CPROVER_lean_c_stored.start[1] = has_a_table ? table : 0;
        __CPROVER_lean_c_stored.size[1] = has_a_table ? rows : 0;
        __CPROVER_lean_c_stored.object = __CPROVER_POINTER_OBJECT(array);
        __CPROVER_lean_c_stored.first = __CPROVER_POINTER_OFFSET(start);
        __CPROVER_lean_c_stored.length = has_a_table ? rows : size;
        __CPROVER_lean_c_stored.place = __VERIFIER_bytes_between(start, place);
        __CPROVER_lean_c_stored.is_outside =
            __CPROVER_POINTER_OBJECT(place) == __CPROVER_POINTER_OBJECT(array) && __CPROVER_lean_c_stored.place >= __CPROVER_lean_c_stored.length;
        __CPROVER_lean_c_stored.kind = kind;
        __CPROVER_lean_c_stored.is_certain = 1;
        __CPROVER_lean_c_stored.is_entered = 0;
        __CPROVER_lean_c_stored.may_start_a_struct = may_start_a_struct;
    }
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
_Bool __VERIFIER_lost_text_fits(const char *place, const char *array, __CPROVER_size_t size, __CPROVER_size_t n, const char *text)
{
__CPROVER_HIDE:;
    __CPROVER_size_t room = __VERIFIER_room(place, array, size);
    if (place == 0 || n <= room) {
        return 1;
    }
    for (__CPROVER_size_t left = __CPROVER_lean_c_longest; left != 0; left = left > 8 ? left - 8 : 0) {
        if (__VERIFIER_ends_among_eight(text, room)) {
            return 1;
        }
        text += 8;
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
