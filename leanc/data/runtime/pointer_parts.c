#line 1 "<builtin-library-__VERIFIER_pointer_parts>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "pointer-primitive"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "conversion"
enum { leanc_pointer = 8, leanc_every_byte = 0xff, leanc_moved_in_part = 0x100, leanc_most_arguments = 32 };
struct leanc_place {
    __CPROVER_size_t object, offset;
};
extern struct leanc_place leanc_watched;
static unsigned leanc_part;
static struct leanc_place leanc_part_from, leanc_left;
static _Bool leanc_is_on_its_way;
static const void *leanc_read, *leanc_passed[leanc_most_arguments];
static __CPROVER_size_t leanc_read_size;

static struct leanc_place leanc_place_of(const void *at)
{
__CPROVER_HIDE:;
    struct leanc_place place = {__CPROVER_POINTER_OBJECT(at), __CPROVER_POINTER_OFFSET(at)};
    return place;
}

static _Bool leanc_same_place(struct leanc_place one, struct leanc_place other)
{
__CPROVER_HIDE:;
    return one.object == other.object && one.offset == other.offset;
}

static _Bool leanc_meets_it(struct leanc_place place, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    return !leanc_is_on_its_way && place.object == leanc_watched.object && place.offset < leanc_watched.offset + leanc_pointer &&
           leanc_watched.offset < place.offset + size;
}

static unsigned leanc_bytes_met(struct leanc_place place, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    __CPROVER_size_t at = leanc_watched.offset, end = place.offset + size;
    unsigned first = place.offset > at ? place.offset - at : 0, behind = end < at + leanc_pointer ? end - at : leanc_pointer;
    return (leanc_every_byte << first) & (leanc_every_byte >> (leanc_pointer - behind));
}

static void leanc_pointer_check(_Bool is_whole)
{
__CPROVER_HIDE:;
    __CPROVER_assert(is_whole, "every pointer that the program reads was written as a whole");
}

void __VERIFIER_pointer_read(const void *at)
{
__CPROVER_HIDE:;
    leanc_pointer_check(leanc_part == 0 || leanc_is_on_its_way || !leanc_same_place(leanc_place_of(at), leanc_watched));
}

void __VERIFIER_no_value_read(void)
{
__CPROVER_HIDE:;
    leanc_read = 0;
}

void __VERIFIER_value_known(const void *from, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    leanc_read = from;
    leanc_read_size = size;
}

void __VERIFIER_value_read(const void *at, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    _Bool any_follows;
    struct leanc_place place = leanc_place_of(at);
    __VERIFIER_value_known(at, size);
    if (any_follows && leanc_part != 0 && leanc_meets_it(place, size)) {
        unsigned bytes = leanc_bytes_met(place, size);
        if (bytes == leanc_every_byte || (leanc_part & (bytes | leanc_moved_in_part)) != 0) {
            leanc_left = place;
            leanc_watched.offset -= place.offset;
            leanc_is_on_its_way = 1;
        }
    }
}

const void *__VERIFIER_value_place(__CPROVER_size_t size)
{
__CPROVER_HIDE:;
    return leanc_read_size == size ? leanc_read : 0;
}

void __VERIFIER_value_passed(int argument, const void *from)
{
__CPROVER_HIDE:;
    leanc_passed[argument] = from;
}

void __VERIFIER_value_stored(const void *at, __CPROVER_size_t size, const void *from)
{
__CPROVER_HIDE:;
    _Bool any_arrives;
    struct leanc_place to = leanc_place_of(at), source = {0, 0};
    if (from != 0) {
        source = leanc_place_of(from);
        if (any_arrives && leanc_is_on_its_way && leanc_same_place(source, leanc_left)) {
            leanc_watched.object = to.object;
            leanc_watched.offset += to.offset;
            leanc_part = leanc_moved_in_part;
            leanc_is_on_its_way = 0;
            source.offset -= to.offset;
            leanc_part_from = source;
            return;
        }
        source.offset -= to.offset;
    }
    if (leanc_meets_it(to, size)) {
        unsigned bytes = leanc_bytes_met(to, size);
        if (bytes != leanc_every_byte && leanc_same_place(source, leanc_part_from)) {
            if (leanc_part == leanc_moved_in_part) {
                return;
            }
            bytes |= leanc_part & leanc_every_byte;
        }
        leanc_part_from = source;
        leanc_part = bytes == leanc_every_byte ? 0 : bytes;
    }
}

void __VERIFIER_value_received(const void *at, __CPROVER_size_t size, int argument)
{
__CPROVER_HIDE:;
    __VERIFIER_value_stored(at, size, leanc_passed[argument]);
}

void __VERIFIER_bytes_copied(const void *at, __CPROVER_size_t size, const void *from)
{
__CPROVER_HIDE:;
    __VERIFIER_value_read(from, size);
    __VERIFIER_value_stored(at, size, from);
}

void __VERIFIER_bytes_stored(const void *at, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    __VERIFIER_value_stored(at, size, 0);
}

void __VERIFIER_shared_place(const void *at, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    leanc_pointer_check(size <= leanc_pointer);
    if (size == leanc_pointer) {
        __VERIFIER_pointer_read(at);
    }
    __VERIFIER_bytes_stored(at, size);
}

void __VERIFIER_bits_stored(const void *at, const void *ones, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    __CPROVER_size_t any;
    struct leanc_place place = leanc_place_of(at), computed = {0, 0};
    if (any < size && ((const unsigned char *)ones)[any] != 0) {
        place.offset += any;
        if (leanc_meets_it(place, 1)) {
            leanc_part = (leanc_part & leanc_every_byte) | leanc_bytes_met(place, 1);
            leanc_part = leanc_part == leanc_every_byte ? leanc_moved_in_part : leanc_part;
            leanc_part_from = computed;
        }
    }
}
#pragma CPROVER check pop
