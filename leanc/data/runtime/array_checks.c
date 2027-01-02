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
extern struct {
    const char *table, *row, *edge;
    __CPROVER_size_t rows, size, kind;
    int row_number, edge_number;
} __CPROVER_lean_c_chosen;
extern const char *__CPROVER_lean_c_sought;
static struct {
    __CPROVER_size_t place;
    _Bool is_stored, is_outside, is_certain, is_entered, is_shared, is_met, is_a_table, is_a_row_alone;
} __CPROVER_lean_c_stored;
_Bool __VERIFIER_is_in_one_object(const char *pointer, const char *other)
{
__CPROVER_HIDE:;
    return __CPROVER_POINTER_OBJECT(pointer) == __CPROVER_POINTER_OBJECT(other);
}
__CPROVER_size_t __VERIFIER_place_in(const char *pointer, const char *array)
{
__CPROVER_HIDE:;
    return (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(pointer) - (__CPROVER_size_t)__CPROVER_POINTER_OFFSET(array);
}
_Bool __VERIFIER_may_be_behind(const char *pointer)
{
__CPROVER_HIDE:;
    return __CPROVER_lean_c_stored.is_stored && __VERIFIER_is_in_one_object(pointer, __CPROVER_lean_c_chosen.table);
}
_Bool __VERIFIER_is_the_only_end(const char *pointer)
{
__CPROVER_HIDE:;
    return pointer == __CPROVER_lean_c_sought && !__CPROVER_lean_c_stored.is_met;
}
_Bool __VERIFIER_is_behind(const char *pointer, __CPROVER_size_t kind, __CPROVER_size_t strictness)
{
__CPROVER_HIDE:;
    __CPROVER_size_t place = __VERIFIER_place_in(pointer, __CPROVER_lean_c_chosen.table);
    _Bool may_be_another = strictness < 2 && (kind < 2 || kind != __CPROVER_lean_c_chosen.kind);
    _Bool may_be_the_struct = kind > 1 ? strictness == 0 || __CPROVER_lean_c_stored.is_shared : kind == 0 && __CPROVER_lean_c_stored.is_shared;
    _Bool may_walk_on = __CPROVER_lean_c_stored.is_a_row_alone && (kind != 1 || place >= __CPROVER_lean_c_chosen.rows);
    if (!__VERIFIER_may_be_behind(pointer) || (may_be_another && __CPROVER_lean_c_stored.is_entered) || may_walk_on) {
        return 0;
    }
    if (place < __CPROVER_lean_c_chosen.rows) {
        return !(may_be_another && may_be_the_struct && pointer == __CPROVER_lean_c_chosen.row);
    }
    return __CPROVER_lean_c_stored.is_outside && place == __CPROVER_lean_c_stored.place &&
           (strictness == 2 || (__CPROVER_lean_c_stored.is_certain && (place != __CPROVER_lean_c_chosen.rows || __VERIFIER_is_the_only_end(pointer))));
}
_Bool __VERIFIER_is_the_first_member(const char *pointer, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    return pointer == __CPROVER_lean_c_chosen.row && __CPROVER_lean_c_chosen.kind == kind + 1;
}
__CPROVER_size_t __VERIFIER_chosen_room(const char *pointer, const char *place, __CPROVER_size_t kind, __CPROVER_size_t strictness)
{
__CPROVER_HIDE:;
    if (place == 0 || !__VERIFIER_is_behind(pointer, kind, strictness)) {
        return ~0ul;
    }
    if (__VERIFIER_place_in(place, __CPROVER_lean_c_chosen.table) >= __CPROVER_lean_c_chosen.rows) {
        return 0;
    }
    __CPROVER_size_t at = __VERIFIER_place_in(place, __CPROVER_lean_c_chosen.row);
    return at < __CPROVER_lean_c_chosen.size ? __CPROVER_lean_c_chosen.size - at : ~0ul;
}
_Bool __VERIFIER_chosen_fits(const char *pointer, const char *place, __CPROVER_size_t kind, __CPROVER_size_t strictness, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    return n <= __VERIFIER_chosen_room(pointer, place, kind, strictness);
}
__CPROVER_size_t __VERIFIER_part_room(
    const char *part, __CPROVER_size_t size, const char *holder, __CPROVER_size_t own_size, const char *table, __CPROVER_size_t rows,
    __CPROVER_size_t kind, __CPROVER_size_t whole, _Bool is_its_own)
{
__CPROVER_HIDE:;
    _Bool is_from_memory = __VERIFIER_is_lost(own_size);
    __CPROVER_size_t known_room = holder == 0 ? ~0ul : __VERIFIER_room(part, table, rows);
    __CPROVER_size_t room = is_from_memory ? __VERIFIER_chosen_room(holder, part, kind, 1) : known_room;
    if (room < size && (is_from_memory ? __VERIFIER_is_the_first_member(holder, kind) : is_its_own)) {
        room = __VERIFIER_room(part, holder, whole);
    }
    return room < size ? room : size;
}
_Bool __VERIFIER_chosen_bytes_fit(const char *pointer, const char *place, __CPROVER_size_t kind, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    if (n <= __VERIFIER_chosen_room(pointer, place, kind, 0)) {
        return 1;
    }
    __CPROVER_size_t end = __VERIFIER_place_in(place, __CPROVER_lean_c_chosen.table) + n;
    __CPROVER_size_t edge = __VERIFIER_place_in(__CPROVER_lean_c_chosen.edge, __CPROVER_lean_c_chosen.table);
    return __CPROVER_lean_c_chosen.size != __CPROVER_lean_c_chosen.rows && place == __CPROVER_lean_c_chosen.row && n <= __CPROVER_lean_c_chosen.rows &&
           end <= __CPROVER_lean_c_chosen.rows && !(edge < end && end < edge + __CPROVER_lean_c_chosen.size);
}
void __VERIFIER_pointer_seen(const char *pointer, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    if (pointer == __CPROVER_lean_c_sought) {
        __CPROVER_lean_c_stored.is_met = 1;
    }
    _Bool is_the_start = pointer == __CPROVER_lean_c_chosen.row;
    if (is_the_start) {
        __CPROVER_lean_c_stored.is_shared = 1;
    }
    if ((kind % 2 == 1 || (kind == 0 && !is_the_start)) && __VERIFIER_is_in_one_object(pointer, __CPROVER_lean_c_chosen.table) &&
        __VERIFIER_place_in(pointer, __CPROVER_lean_c_chosen.table) < __CPROVER_lean_c_chosen.rows) {
        __CPROVER_lean_c_stored.is_entered = 1;
    }
}
void __VERIFIER_pointers_seen_everywhere(void)
{
__CPROVER_HIDE:;
    __CPROVER_lean_c_stored.is_met = __CPROVER_lean_c_stored.is_shared = __CPROVER_lean_c_stored.is_entered = 1;
}
void __VERIFIER_pointer_moved(const char *from, const char *to, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    _Bool is_chosen, is_doubtful = from == __CPROVER_lean_c_chosen.row && __CPROVER_lean_c_stored.is_shared;
    __CPROVER_size_t before = __VERIFIER_place_in(from, __CPROVER_lean_c_chosen.table), place = __VERIFIER_place_in(to, __CPROVER_lean_c_chosen.table);
    _Bool was_inside = before < __CPROVER_lean_c_chosen.rows, was_outside = __CPROVER_lean_c_stored.is_outside && before == __CPROVER_lean_c_stored.place;
    if (!__VERIFIER_may_be_behind(from) || !(was_inside || was_outside)) {
        __VERIFIER_pointer_seen(to, kind);
    } else if (place < __CPROVER_lean_c_chosen.rows) {
        __CPROVER_lean_c_stored.is_entered = __CPROVER_lean_c_stored.is_entered || is_doubtful;
    } else if (is_chosen || !__CPROVER_lean_c_stored.is_outside) {
        _Bool stays_certain = __CPROVER_lean_c_stored.is_certain && (before != __CPROVER_lean_c_chosen.rows || __VERIFIER_is_the_only_end(from));
        __CPROVER_lean_c_stored.is_certain = was_inside ? !is_doubtful : stays_certain;
        __CPROVER_lean_c_stored.is_outside = 1;
        __CPROVER_lean_c_stored.place = place;
    }
}
_Bool __VERIFIER_is_the_chosen_row(const char *row, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    if (size == __CPROVER_lean_c_chosen.rows) {
        return __CPROVER_lean_c_chosen.row == row;
    }
    return __CPROVER_lean_c_chosen.row == row + __CPROVER_lean_c_chosen.row_number * (__CPROVER_ssize_t)size &&
           __CPROVER_lean_c_chosen.edge == row + __CPROVER_lean_c_chosen.edge_number * (__CPROVER_ssize_t)size;
}
void __VERIFIER_chosen_stored(const char *place, _Bool is_a_row_alone)
{
__CPROVER_HIDE:;
    _Bool is_chosen;
    if (is_chosen || !__CPROVER_lean_c_stored.is_stored) {
        __CPROVER_lean_c_stored.is_stored = __CPROVER_lean_c_stored.is_certain = 1;
        __CPROVER_lean_c_stored.is_a_row_alone = is_a_row_alone;
        __CPROVER_lean_c_stored.place = __VERIFIER_place_in(place, __CPROVER_lean_c_chosen.table);
        __CPROVER_lean_c_stored.is_outside =
            __VERIFIER_is_in_one_object(place, __CPROVER_lean_c_chosen.table) && __CPROVER_lean_c_stored.place >= __CPROVER_lean_c_chosen.rows;
    }
}
void __VERIFIER_row_stored(const char *place, const char *row, __CPROVER_size_t size, const char *table, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    _Bool is_in_the_table = table != 0 && __CPROVER_lean_c_stored.is_a_table && __VERIFIER_is_in_one_object(table, __CPROVER_lean_c_chosen.table) &&
                            __VERIFIER_place_in(table, __CPROVER_lean_c_chosen.table) < __CPROVER_lean_c_chosen.rows;
    _Bool is_the_row = __CPROVER_lean_c_chosen.table == row && __CPROVER_lean_c_chosen.rows == size;
    if (size == __CPROVER_lean_c_chosen.size && kind == __CPROVER_lean_c_chosen.kind && (is_in_the_table || is_the_row) &&
        __VERIFIER_is_the_chosen_row(row, size)) {
        __VERIFIER_chosen_stored(place, !is_in_the_table);
    } else if (table != 0) {
        __VERIFIER_pointer_moved(table, place, kind);
    } else {
        __VERIFIER_pointer_seen(place, kind);
    }
}
void __VERIFIER_array_stored(
    const char *place, const char *array, __CPROVER_size_t size, const char *table, __CPROVER_size_t rows, __CPROVER_size_t kind)
{
__CPROVER_HIDE:;
    if (__VERIFIER_is_lost(size)) {
        __VERIFIER_pointer_moved(array, place, kind);
    } else if (array == 0) {
        __VERIFIER_pointer_seen(place, kind);
    } else if (table == 0 || __VERIFIER_is_lost(rows)) {
        __VERIFIER_row_stored(place, array, size, table, kind);
    } else if (rows == 0 && size != 0) {
        __VERIFIER_pointer_moved(array, place, kind);
    } else if (table != __CPROVER_lean_c_chosen.table || rows != __CPROVER_lean_c_chosen.rows) {
        __VERIFIER_pointer_seen(place, kind);
    } else {
        __CPROVER_lean_c_stored.is_a_table = 1;
        if (kind == __CPROVER_lean_c_chosen.kind && size == __CPROVER_lean_c_chosen.size && __VERIFIER_is_the_chosen_row(array, size)) {
            __VERIFIER_chosen_stored(place, 0);
        }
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
    _Bool has_no_table = table == 0 || __VERIFIER_is_lost(rows);
    const char *start = has_no_table ? row : table, *first = __VERIFIER_row_at(place, row, size, table, rows);
    __CPROVER_size_t end = has_no_table ? __CPROVER_OBJECT_SIZE(row) : rows;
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
_Bool __VERIFIER_chosen_text_fits(
    const char *pointer, const char *place, __CPROVER_size_t kind, __CPROVER_size_t strictness, __CPROVER_size_t n, const char *text,
    __CPROVER_size_t longest)
{
__CPROVER_HIDE:;
    __CPROVER_size_t room = __VERIFIER_chosen_room(pointer, place, kind, strictness);
    if (n <= room) {
        return 1;
    }
    for (__CPROVER_size_t left = longest == 0 ? __CPROVER_lean_c_chosen.size : longest; left != 0; left = left > 8 ? left - 8 : 0) {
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
void __VERIFIER_ends_if(_Bool is_behind)
{
__CPROVER_HIDE:;
    __CPROVER_assume(!is_behind);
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
