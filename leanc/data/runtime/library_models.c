#line 1 "<builtin-library-strcmp>"
int strcmp(const char *s1, const char *s2)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int leanc_any_magnitude;
    __CPROVER_assume(leanc_any_magnitude > 0);
    __CPROVER_size_t i = 0;
    unsigned char ch1, ch2;
    do {
        ch1 = left[i];
        ch2 = right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -leanc_any_magnitude : leanc_any_magnitude;
        }
        i++;
    } while (ch1 != 0);
    return 0;
}

#line 1 "<builtin-library-strncmp>"
int strncmp(const char *s1, const char *s2, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int leanc_any_magnitude;
    __CPROVER_assume(leanc_any_magnitude > 0);
    __CPROVER_size_t i = 0;
    unsigned char ch1, ch2;
    if (n == 0) {
        return 0;
    }
    do {
        ch1 = left[i];
        ch2 = right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -leanc_any_magnitude : leanc_any_magnitude;
        }
        i++;
    } while (ch1 != 0 && i < n);
    return 0;
}

#line 1 "<builtin-library-strcasecmp>"
int strcasecmp(const char *s1, const char *s2)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int leanc_any_magnitude;
    __CPROVER_assume(leanc_any_magnitude > 0);
    __CPROVER_size_t i = 0;
    int ch1, ch2;
    do {
        ch1 = left[i] >= 'A' && left[i] <= 'Z' ? left[i] + ('a' - 'A') : left[i];
        ch2 = right[i] >= 'A' && right[i] <= 'Z' ? right[i] + ('a' - 'A') : right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -leanc_any_magnitude : leanc_any_magnitude;
        }
        i++;
    } while (ch1 != 0);
    return 0;
}

#line 1 "<builtin-library-strncasecmp>"
int strncasecmp(const char *s1, const char *s2, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int leanc_any_magnitude;
    __CPROVER_assume(leanc_any_magnitude > 0);
    __CPROVER_size_t i = 0;
    int ch1, ch2;
    if (n == 0) {
        return 0;
    }
    do {
        ch1 = left[i] >= 'A' && left[i] <= 'Z' ? left[i] + ('a' - 'A') : left[i];
        ch2 = right[i] >= 'A' && right[i] <= 'Z' ? right[i] + ('a' - 'A') : right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -leanc_any_magnitude : leanc_any_magnitude;
        }
        i++;
    } while (ch1 != 0 && i < n);
    return 0;
}

#line 1 "<builtin-library-memcmp>"
int memcmp(const void *s1, const void *s2, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(__CPROVER_r_ok(s1, n), "memcmp region 1 readable");
    __CPROVER_precondition(__CPROVER_r_ok(s2, n), "memcmp region 2 readable");
    const unsigned char *left = s1, *right = s2;
    int leanc_any_magnitude;
    __CPROVER_assume(leanc_any_magnitude > 0);
    for (; n != 0; n--) {
        int difference = (*left++) - (*right++);
        if (difference != 0) {
            return difference < 0 ? -leanc_any_magnitude : leanc_any_magnitude;
        }
    }
    return 0;
}

#line 1 "<builtin-library-memcpy>"
static __CPROVER_size_t __VERIFIER_leanc_size(__CPROVER_size_t n);
static void __VERIFIER_leanc_load(char *copy, const char *src);
static void __VERIFIER_leanc_store(char *dst, const char *bytes, __CPROVER_size_t n);
static void __VERIFIER_leanc_known_object(const char *pointer);

void *memcpy(void *dst, const void *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(
        __CPROVER_POINTER_OBJECT(dst) != __CPROVER_POINTER_OBJECT(src) ||
        (const char *)src >= (const char *)dst + n || (const char *)dst >= (const char *)src + n,
        "memcpy src/dst overlap");
    __CPROVER_precondition(__CPROVER_r_ok(src, n), "memcpy source region readable");
    __CPROVER_precondition(__CPROVER_w_ok(dst, n), "memcpy destination region writeable");
    __CPROVER_assume(__CPROVER_r_ok(src, n) && __CPROVER_w_ok(dst, n));
    if (n > 0) {
        n = __VERIFIER_leanc_size(n);
        char bytes[n];
        __VERIFIER_leanc_load(bytes, src);
        __VERIFIER_leanc_known_object(dst);
        __VERIFIER_leanc_store(dst, bytes, n);
    }
    return dst;
}

#line 1 "<builtin-library-memmove>"
static __CPROVER_size_t __VERIFIER_leanc_size(__CPROVER_size_t n);
static void __VERIFIER_leanc_load(char *copy, const char *src);
static void __VERIFIER_leanc_store(char *dst, const char *bytes, __CPROVER_size_t n);
static void __VERIFIER_leanc_known_object(const char *pointer);

void *memmove(void *dst, const void *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(__CPROVER_r_ok(src, n), "memmove source region readable");
    __CPROVER_precondition(__CPROVER_w_ok(dst, n), "memmove destination region writeable");
    __CPROVER_assume(__CPROVER_r_ok(src, n) && __CPROVER_w_ok(dst, n));
    if (n > 0) {
        n = __VERIFIER_leanc_size(n);
        char bytes[n];
        __VERIFIER_leanc_load(bytes, src);
        __VERIFIER_leanc_known_object(dst);
        __VERIFIER_leanc_store(dst, bytes, n);
    }
    return dst;
}

#line 1 "<builtin-library-memset>"
static __CPROVER_size_t __VERIFIER_leanc_size(__CPROVER_size_t n);
static void __VERIFIER_leanc_store(char *dst, const char *bytes, __CPROVER_size_t n);
static void __VERIFIER_leanc_known_object(const char *pointer);

void *memset(void *s, int c, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(__CPROVER_w_ok(s, n), "memset destination region writeable");
    __CPROVER_assume(__CPROVER_w_ok(s, n));
    if (n > 0) {
        n = __VERIFIER_leanc_size(n);
        unsigned char bytes[n];
        __CPROVER_array_set(bytes, (unsigned char)c);
        __VERIFIER_leanc_known_object(s);
        __VERIFIER_leanc_store(s, (const char *)bytes, n);
    }
    return s;
}

#line 1 "<builtin-library-__builtin_memset>"
static __CPROVER_size_t __VERIFIER_leanc_size(__CPROVER_size_t n);
static void __VERIFIER_leanc_store(char *dst, const char *bytes, __CPROVER_size_t n);
static void __VERIFIER_leanc_known_object(const char *pointer);

void *__builtin_memset(void *s, int c, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(__CPROVER_w_ok(s, n), "memset destination region writeable");
    __CPROVER_assume(__CPROVER_w_ok(s, n));
    if (n > 0) {
        n = __VERIFIER_leanc_size(n);
        unsigned char bytes[n];
        __CPROVER_array_set(bytes, (unsigned char)c);
        __VERIFIER_leanc_known_object(s);
        __VERIFIER_leanc_store(s, (const char *)bytes, n);
    }
    return s;
}

#line 1 "<builtin-library-__CPROVER_havoc_slice>"
static void __VERIFIER_leanc_make_arbitrary(void *dst, __CPROVER_size_t n);
static void __VERIFIER_leanc_known_object(const char *pointer);

void __CPROVER_havoc_slice(void *p, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_assert(__CPROVER_w_ok(p, n), "havoc_slice region writeable");
    if (n > 0) {
        __VERIFIER_leanc_known_object(p);
        __VERIFIER_leanc_make_arbitrary(p, n);
    }
}

#line 1 "<builtin-library-__CPROVER_contracts_write_set_havoc_slice>"
struct leanc_assigned_range {
    __CPROVER_bool is_writable;
    __CPROVER_size_t size;
    void *lb;
    void *ub;
};
struct leanc_assigned_ranges {
    __CPROVER_size_t max_elems;
    struct leanc_assigned_range *elems;
};
static __CPROVER_size_t __VERIFIER_leanc_size(__CPROVER_size_t n);
static __CPROVER_bool __VERIFIER_leanc_known_size(const char *dst);
static void __VERIFIER_leanc_store(char *dst, const char *bytes, __CPROVER_size_t n);

static __CPROVER_bool leanc_holds(const char *begin, const char *any_bytes, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_size_t any;
    return any >= n || begin[any] == any_bytes[any] || begin[any] == (any_bytes[any] != 0);
}

void __CPROVER_contracts_write_set_havoc_slice(struct leanc_assigned_ranges *set, __CPROVER_size_t idx)
{
__CPROVER_HIDE:;
    struct leanc_assigned_range range = set->elems[idx];
    if (range.is_writable && range.size > 0) {
        char *begin = range.lb;
        range.size = __VERIFIER_leanc_size(range.size);
        __CPROVER_bool is_complete;
        if (__CPROVER_DYNAMIC_OBJECT(begin) && !__VERIFIER_leanc_known_size(begin)) {
            char any_bytes[range.size + 1];
            any_bytes[range.size] = begin[range.size];
            __CPROVER_array_replace(begin, any_bytes);
            is_complete = leanc_holds(begin, any_bytes, range.size);
        } else {
            char any_bytes[range.size];
            __VERIFIER_leanc_store(begin, any_bytes, range.size);
            is_complete = leanc_holds(begin, any_bytes, range.size);
        }
        __CPROVER_assert(is_complete, "leanc_model: every byte of an __CPROVER_object_upto range is arbitrary");
    }
}

#line 1 "<builtin-library-strcpy>"
static __CPROVER_size_t leanc_bytes_apart(const char *one, const char *other, __CPROVER_size_t further);
static void leanc_text_copied(const char *dst, const char *src, __CPROVER_size_t n);

char *strcpy(char *dst, const char *src)
{
__CPROVER_HIDE:;
    leanc_text_copied(dst, src, ~0ul);
    __CPROVER_size_t i = 0, apart = leanc_bytes_apart(src, dst, 0);
    char ch;
    do {
        ch = src[i];
        dst[i] = ch;
        i++;
    } while (ch != (char)0 && i != apart);
    __CPROVER_assert(ch == (char)0 && apart != 0, "strcpy src/dst overlap");
    return dst;
}

#line 1 "<builtin-library-strncpy>"
static __CPROVER_size_t leanc_bytes_apart(const char *one, const char *other, __CPROVER_size_t further);
static void leanc_text_copied(const char *dst, const char *src, __CPROVER_size_t n);

char *strncpy(char *dst, const char *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    leanc_text_copied(dst, src, n);
    __CPROVER_size_t i = 0, apart = leanc_bytes_apart(src, dst, 0);
    char ch;
    _Bool end;
    for (end = 0; i < n; i++) {
        __CPROVER_assert(
            i != apart || (end && __CPROVER_POINTER_OFFSET(src) < __CPROVER_POINTER_OFFSET(dst)), "strncpy src/dst overlap");
        ch = end ? 0 : src[i];
        dst[i] = ch;
        end = end || ch == (char)0;
    }
    return dst;
}

#line 1 "<builtin-library-strcat>"
static __CPROVER_size_t leanc_bytes_apart(const char *one, const char *other, __CPROVER_size_t further);
static void leanc_text_copied(const char *dst, const char *src, __CPROVER_size_t n);

char *strcat(char *dst, const char *src)
{
__CPROVER_HIDE:;
    leanc_text_copied(dst, src, ~0ul);
    __CPROVER_size_t i = 0, j = 0;
    while (dst[i] != 0) {
        i++;
    }
    __CPROVER_size_t apart = leanc_bytes_apart(src, dst, i);
    char *end = dst + i, ch;
    do {
        ch = src[j];
        end[j] = ch;
        j++;
    } while (ch != (char)0 && j != apart);
    char *last = end + j;
    __CPROVER_assert(ch == (char)0 && apart != 0, "strcat src/dst overlap");
    return dst;
}

#line 1 "<builtin-library-strncat>"
static void leanc_text_copied(const char *dst, const char *src, __CPROVER_size_t n);

char *strncat(char *dst, const char *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    leanc_text_copied(dst, src, n);
    __CPROVER_size_t i = 0, j = 0;
    while (dst[i] != 0) {
        i++;
    }
    char *end = dst + i, ch = 1;
    for (; j < n && ch != (char)0; ++j) {
        ch = src[j];
        end[j] = ch;
    }
    char *last = end + j;
    if (ch != (char)0) {
        *last = '\0';
        last++;
    }
    __CPROVER_assert(
        n == 0 || __CPROVER_POINTER_OBJECT(dst) != __CPROVER_POINTER_OBJECT(src) || src >= last || dst >= src + j,
        "strncat src/dst overlap");
    return dst;
}

#line 1 "<builtin-library-leanc_every_text_is_seen>"
static void leanc_text_copied(const char *dst, const char *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
}

#line 1 "<builtin-library-leanc_a_text_is_unseen>"
static __CPROVER_size_t leanc_bytes_apart(const char *one, const char *other, __CPROVER_size_t further);

static void leanc_text_copied(const char *dst, const char *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_assert(
        leanc_bytes_apart(src, dst, 0) >= n,
        "a text is copied inside one object, in a program that copies texts through pointers behind which Lean C cannot see every array");
}

#line 1 "<builtin-library-leanc_bytes_apart>"
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
static __CPROVER_size_t leanc_bytes_apart(const char *one, const char *other, __CPROVER_size_t further)
{
__CPROVER_HIDE:;
    __CPROVER_size_t from = __CPROVER_POINTER_OFFSET(one), to = __CPROVER_POINTER_OFFSET(other) + further;
    return __CPROVER_POINTER_OBJECT(one) != __CPROVER_POINTER_OBJECT(other) ? ~0ul : from < to ? to - from : from - to;
}
#pragma CPROVER check pop

#line 1 "<builtin-library-realloc>"
static void __VERIFIER_leanc_keep_bytes(char *moved, const char *old);
static __CPROVER_bool __VERIFIER_leanc_known_size(const char *dst);
static __CPROVER_size_t __VERIFIER_leanc_zero_symex_does_not_know(void);
static void leanc_library_errno(void);
void *malloc(__CPROVER_size_t malloc_size);
void free(void *ptr);

void *realloc(void *ptr, __CPROVER_size_t malloc_size)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(ptr == 0 || __CPROVER_DYNAMIC_OBJECT(ptr), "realloc argument is dynamic object");
    leanc_library_errno();
    if (ptr == 0) {
        return malloc(malloc_size);
    }
    __CPROVER_bool leanc_any_null;
    if (malloc_size == 0 && leanc_any_null) {
        free(ptr);
        return (void *)0;
    }
    __CPROVER_bool leanc_any_stays;
    if (malloc_size <= __CPROVER_OBJECT_SIZE(ptr) && leanc_any_stays) {
        return ptr;
    }
    if (!__VERIFIER_leanc_known_size(ptr)) {
        malloc_size += __VERIFIER_leanc_zero_symex_does_not_know();
    }
    void *moved = malloc((malloc_size & 1) == 2 ? 0 : malloc_size);
    if (moved != (void *)0) {
        __VERIFIER_leanc_keep_bytes(moved, ptr);
        free(ptr);
    }
    return moved;
}

#line 1 "<builtin-library-malloc>"
static void leanc_library_errno(void);
static __CPROVER_bool leanc_library_block_is_too_long(__CPROVER_size_t size);
static __CPROVER_bool leanc_library_allocation_fails(void);
static __CPROVER_size_t leanc_library_block_size(__CPROVER_size_t size);
static void leanc_library_note_block(const char *block, __CPROVER_size_t size);

void *malloc(__CPROVER_size_t malloc_size)
{
__CPROVER_HIDE:;
    leanc_library_errno();
    if (leanc_library_block_is_too_long(malloc_size)) {
        return (void *)0;
    }
    void *allocated = __CPROVER_allocate(leanc_library_block_size(malloc_size), 0);
    leanc_library_note_block(allocated, malloc_size);
    if (leanc_library_allocation_fails()) {
        return (void *)0;
    }
    __CPROVER_bool leanc_any_leak;
    __CPROVER_memory_leak = leanc_any_leak ? allocated : __CPROVER_memory_leak;
    __CPROVER_assert(__CPROVER_OBJECT_SIZE(allocated) == malloc_size, "leanc_model: the block has the size the program asks for");
    return allocated;
}

#line 1 "<builtin-library-calloc>"
static void leanc_library_errno(void);
static __CPROVER_bool leanc_library_block_is_too_long(__CPROVER_size_t size);
static __CPROVER_bool leanc_library_allocation_fails(void);
static __CPROVER_size_t leanc_library_block_size(__CPROVER_size_t size);
static void leanc_library_note_block(const char *block, __CPROVER_size_t size);

#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "pointer-primitive"
static void __VERIFIER_hide_the_zeros(char *block)
{
__CPROVER_HIDE:;
    const char *end = block + __CPROVER_OBJECT_SIZE(block), *same_end = end;
    if (!__CPROVER_array_equal(end, same_end)) {
        unsigned char leanc_any_byte;
        *block = (leanc_any_byte & 1) == 2;
    }
}
#pragma CPROVER check pop

void *calloc(__CPROVER_size_t nmemb, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    leanc_library_errno();
    __CPROVER_size_t alloc_size;
    if (__builtin_mul_overflow(nmemb, size, &alloc_size) || leanc_library_block_is_too_long(alloc_size)) {
        return (void *)0;
    }
    void *allocated = __CPROVER_allocate(leanc_library_block_size(alloc_size), 1);
    __VERIFIER_hide_the_zeros(allocated);
    leanc_library_note_block(allocated, alloc_size);
    if (leanc_library_allocation_fails()) {
        return (void *)0;
    }
    __CPROVER_bool leanc_any_leak;
    __CPROVER_memory_leak = leanc_any_leak ? allocated : __CPROVER_memory_leak;
    __CPROVER_assert(__CPROVER_OBJECT_SIZE(allocated) == alloc_size, "leanc_model: the block has the size the program asks for");
    return allocated;
}

#line 1 "<builtin-library-tolower>"
int tolower(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "tolower argument is EOF or an unsigned char");
    return c >= 'A' && c <= 'Z' ? c + ('a' - 'A') : c;
}

#line 1 "<builtin-library-toupper>"
int toupper(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "toupper argument is EOF or an unsigned char");
    return c >= 'a' && c <= 'z' ? c - ('a' - 'A') : c;
}

#line 1 "<builtin-library-putchar>"
static void leanc_library_errno(void);

int putchar(int c)
{
__CPROVER_HIDE:;
    leanc_library_errno();
    __CPROVER_bool leanc_any_error;
    __CPROVER_bool leanc_any_converted;
    return leanc_any_error ? -1 : leanc_any_converted ? (c & 255) : c;
}

#line 1 "<builtin-library-puts>"
static void leanc_library_errno(void);

int puts(const char *s)
{
__CPROVER_HIDE:;
    __CPROVER_bool readable = __CPROVER_r_ok(s, 1);
    __CPROVER_assert(readable, "puts argument points to a string");
    if (readable) {
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
        __CPROVER_size_t left = __CPROVER_OBJECT_SIZE(s) - __CPROVER_POINTER_OFFSET(s);
#pragma CPROVER check pop
        if (s[left - 1] != 0) {
            const char *next = s;
            while (left != 0 && *next++ != 0) {
                left--;
            }
            __CPROVER_assert(left != 0, "puts argument is a terminated string");
        }
    }
    leanc_library_errno();
    int leanc_any_result;
    __CPROVER_assume(leanc_any_result >= -1);
    return leanc_any_result;
}

#line 1 "<builtin-library-fputs>"
struct _IO_FILE;
extern struct _IO_FILE *stdout;
extern struct _IO_FILE *stderr;
static void leanc_library_errno(void);

int fputs(const char *s, struct _IO_FILE *stream)
{
__CPROVER_HIDE:;
    __CPROVER_bool readable = __CPROVER_r_ok(s, 1);
    __CPROVER_assert(readable, "fputs argument points to a string");
    if (readable) {
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
        __CPROVER_size_t left = __CPROVER_OBJECT_SIZE(s) - __CPROVER_POINTER_OFFSET(s);
#pragma CPROVER check pop
        if (s[left - 1] != 0) {
            const char *next = s;
            while (left != 0 && *next++ != 0) {
                left--;
            }
            __CPROVER_assert(left != 0, "fputs argument is a terminated string");
        }
    }
    if (stream != stdout && stream != stderr) {
        __CPROVER_assert(__CPROVER_r_ok(stream, 216), "fputs stream is a FILE object");
    }
    leanc_library_errno();
    int leanc_any_result;
    return leanc_any_result;
}

#line 1 "<builtin-library-printf>"
static void leanc_library_errno(void);

int printf(const char *format, ...)
{
__CPROVER_HIDE:;
    (void)*format;
    leanc_library_errno();
    int leanc_any_result;
    return leanc_any_result;
}

#line 1 "<builtin-library-fprintf>"
struct _IO_FILE;
extern struct _IO_FILE *stdout;
extern struct _IO_FILE *stderr;
static void leanc_library_errno(void);

int fprintf(struct _IO_FILE *stream, const char *format, ...)
{
__CPROVER_HIDE:;
    (void)*format;
    if (stream != stdout && stream != stderr) {
        __CPROVER_assert(__CPROVER_r_ok(stream, 216), "fprintf stream is a FILE object");
    }
    leanc_library_errno();
    int leanc_any_result;
    return leanc_any_result;
}

#line 1 "<builtin-library-fputc>"
struct _IO_FILE;
extern struct _IO_FILE *stdout;
extern struct _IO_FILE *stderr;
static void leanc_library_errno(void);

int fputc(int c, struct _IO_FILE *stream)
{
__CPROVER_HIDE:;
    if (stream != stdout && stream != stderr) {
        __CPROVER_assert(__CPROVER_r_ok(stream, 216), "fputc stream is a FILE object");
    }
    leanc_library_errno();
    __CPROVER_bool leanc_any_error;
    return leanc_any_error ? -1 : (c & 255);
}

#line 1 "<builtin-library-sprintf>"
#pragma CPROVER check push
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "pointer-primitive"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "signed-overflow"
#pragma CPROVER check disable "conversion"
static void leanc_library_errno(void);
static __CPROVER_size_t leanc_text_limit(const char *text, __CPROVER_size_t most, __CPROVER_size_t room);
static __CPROVER_size_t leanc_text_length(const char *text, __CPROVER_size_t limit);

int sprintf(char *s, const char *format, ...)
{
__CPROVER_HIDE:;
    __CPROVER_size_t n = ~0ul, length;
    (void)*format;
    leanc_library_errno();
    __CPROVER_assert(length <= 2147483647, "the length of the text that sprintf makes fits an int");
    return (int)length;
}
#pragma CPROVER check pop

#line 1 "<builtin-library-snprintf>"
#pragma CPROVER check push
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "pointer-primitive"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "signed-overflow"
#pragma CPROVER check disable "conversion"
static void leanc_library_errno(void);
static __CPROVER_size_t leanc_text_limit(const char *text, __CPROVER_size_t most, __CPROVER_size_t room);
static __CPROVER_size_t leanc_text_length(const char *text, __CPROVER_size_t limit);

int snprintf(char *s, __CPROVER_size_t n, const char *format, ...)
{
__CPROVER_HIDE:;
    __CPROVER_size_t length;
    (void)*format;
    leanc_library_errno();
    __CPROVER_assert(length <= 2147483647, "the length of the text that snprintf makes fits an int");
    return (int)length;
}
#pragma CPROVER check pop

#line 1 "<builtin-library-__VERIFIER_text_ends>"
static __CPROVER_bool leanc_text_ends_in_array(const char *text, __CPROVER_size_t most, __CPROVER_size_t room, __CPROVER_size_t length);

_Bool __VERIFIER_text_ends(const char *text, long place, long length, unsigned long most)
{
__CPROVER_HIDE:;
    return length < 0 || (place >= 0 && place <= length && leanc_text_ends_in_array(text, most, length - place, length));
}

#line 1 "<builtin-library-leanc_text>"
#pragma CPROVER check push
#pragma CPROVER check disable "bounds"
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "pointer-primitive"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "signed-overflow"
#pragma CPROVER check disable "conversion"
static __CPROVER_bool leanc_text_ends(const char *text, __CPROVER_size_t most, __CPROVER_size_t room)
{
__CPROVER_HIDE:;
    if (most == 0 || !__CPROVER_r_ok(text, 1)) {
        return most == 0 && text != (const char *)0;
    }
    __CPROVER_size_t left = __CPROVER_OBJECT_SIZE(text) - __CPROVER_POINTER_OFFSET(text);
    left = room < left ? room : left;
    const char *final = &text[left - 1];
    if (left < most && *final != 0) {
        const char *next = text;
        while (left != 0 && *next++ != 0) {
            left--;
        }
    }
    return left != 0;
}

static __CPROVER_size_t leanc_text_limit(const char *text, __CPROVER_size_t most, __CPROVER_size_t room)
{
__CPROVER_HIDE:;
    __CPROVER_size_t left = __CPROVER_r_ok(text, 1) ? __CPROVER_OBJECT_SIZE(text) - __CPROVER_POINTER_OFFSET(text) : 0;
    __CPROVER_size_t limit = left < most ? left : most;
    return room < limit ? room : limit;
}

static __CPROVER_size_t leanc_text_length(const char *text, __CPROVER_size_t limit)
{
__CPROVER_HIDE:;
    __CPROVER_size_t length = 0;
    while (length < limit && text[length] != 0) {
        length++;
    }
    return length;
}

static __CPROVER_bool leanc_text_ends_in_array(const char *text, __CPROVER_size_t most, __CPROVER_size_t room, __CPROVER_size_t length)
{
__CPROVER_HIDE:;
    __CPROVER_size_t left = leanc_text_limit(text, most, room);
    if (left == most) {
        return text != (const char *)0;
    }
    const char *final = &text[left - 1];
    if (left != 0 && *final != 0) {
        __CPROVER_size_t unread = length;
        while (unread-- != 0 && left != 0 && *text++ != 0) {
            left--;
        }
    }
    return left != 0;
}
#pragma CPROVER check pop

#line 1 "<builtin-library-leanc_errno_unread>"
static void leanc_library_errno(void)
{
}

#line 1 "<builtin-library-leanc_errno_changed>"
int *__errno_location(void);

static void leanc_library_errno(void)
{
__CPROVER_HIDE:;
    __CPROVER_bool leanc_any_change;
    if (leanc_any_change) {
        int leanc_any_errno;
        __CPROVER_assume(leanc_any_errno > 0);
        *__errno_location() = leanc_any_errno;
    }
}

#line 1 "<builtin-library-leanc_allocation_never_fails>"
static __CPROVER_bool leanc_library_block_is_too_long(__CPROVER_size_t size)
{
    return 0;
}

static __CPROVER_bool leanc_library_allocation_fails(void)
{
    return 0;
}

#line 1 "<builtin-library-leanc_allocation_may_fail>"
static __CPROVER_bool leanc_library_block_is_too_long(__CPROVER_size_t size)
{
    return size > __CPROVER_max_malloc_size;
}

static __CPROVER_bool leanc_library_allocation_fails(void)
{
__CPROVER_HIDE:;
    __CPROVER_bool leanc_any_failure;
    return leanc_any_failure;
}

#line 1 "<builtin-library-leanc_blocks_of_elements>"
static __CPROVER_size_t leanc_library_block_size(__CPROVER_size_t size)
{
    return size;
}

static void leanc_library_note_block(const char *block, __CPROVER_size_t size)
{
}

#line 1 "<builtin-library-leanc_blocks_of_bytes>"
static void __VERIFIER_leanc_note_block(const char *block, __CPROVER_size_t size);

static __CPROVER_size_t leanc_library_block_size(__CPROVER_size_t size)
{
    return (size & 1) == 2 ? 0 : size;
}

static void leanc_library_note_block(const char *block, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    __VERIFIER_leanc_note_block(block, size);
}

#line 1 "<builtin-library-leanc_known_sizes>"
static __CPROVER_bool __VERIFIER_leanc_known_offset(const char *pointer);

#pragma CPROVER check push
#pragma CPROVER check disable "pointer-overflow"
static __CPROVER_bool leanc_library_symex_knows(__CPROVER_size_t size)
{
__CPROVER_HIDE:;
    static char probe[1];
    return __VERIFIER_leanc_known_offset(probe + size);
}
#pragma CPROVER check pop

#line 1 "<builtin-library-leanc_listed_sizes>"
static __CPROVER_size_t leanc_library_block_size(__CPROVER_size_t size);
static void __VERIFIER_leanc_keep_bytes(char *moved, const char *old);

enum { leanc_no_realloc, leanc_realloc_of_null, leanc_realloc_that_moves };
static int leanc_library_realloc;
static const char *leanc_library_moved;

static void *leanc_library_filled(void *allocated)
{
__CPROVER_HIDE:;
    if (leanc_library_realloc == leanc_realloc_that_moves) {
        __VERIFIER_leanc_keep_bytes(allocated, leanc_library_moved);
    }
    return allocated;
}

static void leanc_library_other_size(void)
{
__CPROVER_HIDE:;
    __CPROVER_assert(0, "leanc_model: every block has a size that the model lists");
    __CPROVER_assume(0);
}

#line 1 "<builtin-library-leanc_listed_realloc>"
static __CPROVER_bool __VERIFIER_leanc_known_size(const char *dst);
static __CPROVER_size_t __VERIFIER_leanc_zero_symex_does_not_know(void);
static void leanc_library_errno(void);
void *malloc(__CPROVER_size_t malloc_size);
void free(void *ptr);

void *leanc_listed_realloc(void *ptr, __CPROVER_size_t malloc_size)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(ptr == 0 || __CPROVER_DYNAMIC_OBJECT(ptr), "realloc argument is dynamic object");
    leanc_library_errno();
    if (ptr == 0) {
        leanc_library_realloc = leanc_realloc_of_null;
        void *first = malloc(malloc_size);
        leanc_library_realloc = leanc_no_realloc;
        return first;
    }
    __CPROVER_bool leanc_any_null;
    if (malloc_size == 0 && leanc_any_null) {
        free(ptr);
        return (void *)0;
    }
    __CPROVER_bool leanc_any_stays;
    if (malloc_size <= __CPROVER_OBJECT_SIZE(ptr) && leanc_any_stays) {
        return ptr;
    }
    if (!__VERIFIER_leanc_known_size(ptr) || __CPROVER_OBJECT_SIZE(ptr) == leanc_size_of_a_block_of_any_size) {
        malloc_size += __VERIFIER_leanc_zero_symex_does_not_know();
    }
    leanc_library_moved = ptr;
    leanc_library_realloc = leanc_realloc_that_moves;
    void *moved = malloc((malloc_size & 1) == 2 ? 0 : malloc_size);
    leanc_library_realloc = leanc_no_realloc;
    leanc_library_moved = (const char *)0;
    if (moved != (void *)0) {
        free(ptr);
    }
    return moved;
}

#line 1 "<builtin-library-__atomic_test_and_set>"
_Bool __atomic_test_and_set(void *ptr, int memorder)
{
__CPROVER_HIDE:;
    __CPROVER_bool leanc_any_flag;
    __CPROVER_atomic_begin();
    _Bool was_set = *(char *)ptr == 1 || (*(char *)ptr != 0 && leanc_any_flag);
    *(char *)ptr = 1;
    __CPROVER_atomic_end();
    return was_set;
}

#line 1 "<builtin-library-leanc_memory>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "pointer-primitive"
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "signed-overflow"
#pragma CPROVER check disable "conversion"
static __CPROVER_bool __VERIFIER_leanc_known_offset(const char *pointer)
{
__CPROVER_HIDE:;
    const char *same_address = pointer;
    return __CPROVER_array_equal(pointer, same_address);
}

static __CPROVER_size_t __VERIFIER_leanc_zero_symex_does_not_know(void)
{
__CPROVER_HIDE:;
    unsigned char leanc_any_byte;
    return (leanc_any_byte & 1) == 2;
}

static __CPROVER_size_t __VERIFIER_leanc_size(__CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_size_t leanc_any_size;
    return (n & 1) == 2 ? leanc_any_size : n;
}

static void __VERIFIER_leanc_load(char *copy, const char *src)
{
__CPROVER_HIDE:;
    if (__VERIFIER_leanc_known_offset(src - __CPROVER_POINTER_OFFSET(src))) {
        __CPROVER_array_copy(copy, src);
    } else {
        __CPROVER_array_copy(copy, src + __VERIFIER_leanc_zero_symex_does_not_know());
    }
}

static void __VERIFIER_leanc_write_ends(char *dst, const char *bytes, __CPROVER_size_t n);
static void __VERIFIER_leanc_store_into_a_block(char *dst, const char *bytes, __CPROVER_size_t n);
static __CPROVER_bool __VERIFIER_leanc_without_elements(const char *dst);
static __CPROVER_bool __VERIFIER_leanc_loses_bytes_at(__CPROVER_size_t size, __CPROVER_size_t at);
static __CPROVER_bool __VERIFIER_leanc_cuts_a_member(__CPROVER_size_t size, __CPROVER_size_t at, __CPROVER_size_t n);

static __CPROVER_bool __VERIFIER_leanc_one_object(const char *dst)
{
__CPROVER_HIDE:;
    return __VERIFIER_leanc_known_offset(dst - __CPROVER_POINTER_OFFSET(dst));
}

static __CPROVER_bool __VERIFIER_leanc_known_size(const char *dst)
{
__CPROVER_HIDE:;
    const char *object = dst - __CPROVER_POINTER_OFFSET(dst);
    return __VERIFIER_leanc_known_offset(object) && __VERIFIER_leanc_known_offset(object + __CPROVER_OBJECT_SIZE(dst));
}

enum { leanc_exact_store, leanc_plain_store, leanc_through_the_window, leanc_with_both_ends };

static int __VERIFIER_leanc_way_among(const char *dst, __CPROVER_bool only_bytes)
{
__CPROVER_HIDE:;
    __CPROVER_bool known_size = __VERIFIER_leanc_known_size(dst);
    __CPROVER_bool without_elements = known_size && __VERIFIER_leanc_without_elements(dst);
    if (without_elements && __VERIFIER_leanc_known_offset(dst) &&
        !__VERIFIER_leanc_loses_bytes_at(__CPROVER_OBJECT_SIZE(dst), __CPROVER_POINTER_OFFSET(dst))) {
        return leanc_exact_store;
    }
    if (leanc_every_object_fits || (known_size && __CPROVER_OBJECT_SIZE(dst) <= sizeof(leanc_window))) {
        return leanc_through_the_window;
    }
    if (only_bytes || without_elements || (leanc_blocks_are_bytes && !known_size && __VERIFIER_leanc_one_object(dst))) {
        return leanc_plain_store;
    }
    return leanc_with_both_ends;
}

static int __VERIFIER_leanc_way(const char *dst)
{
__CPROVER_HIDE:;
    return __VERIFIER_leanc_way_among(dst, leanc_only_bytes);
}

static int __VERIFIER_leanc_way_of_a_havoc(const char *dst, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    char probe[1];
    return __VERIFIER_leanc_known_offset(probe + n) ? leanc_plain_store : __VERIFIER_leanc_way(dst);
}

static __CPROVER_size_t __VERIFIER_leanc_kept_bytes(int way)
{
__CPROVER_HIDE:;
    return way == leanc_through_the_window ? sizeof(leanc_window) : way == leanc_with_both_ends ? sizeof(leanc_end) : 1;
}

static void __VERIFIER_leanc_before_store(char *kept, char *dst, __CPROVER_size_t n, int way)
{
__CPROVER_HIDE:;
    char *place = dst + __VERIFIER_leanc_zero_symex_does_not_know();
    if (way == leanc_through_the_window) {
        *(leanc_window *)kept = *(leanc_window *)place;
    } else if (way == leanc_with_both_ends) {
        *(leanc_end *)kept = *(leanc_end *)(place + n);
    }
}

static void __VERIFIER_leanc_after_store(char *kept, char *dst, const char *bytes, __CPROVER_size_t n, int way)
{
__CPROVER_HIDE:;
    char *place = dst + __VERIFIER_leanc_zero_symex_does_not_know();
    if (way == leanc_through_the_window) {
        __CPROVER_array_replace(kept, bytes);
        *(leanc_window *)place = *(leanc_window *)kept;
    } else if (way == leanc_with_both_ends) {
        __VERIFIER_leanc_write_ends(place, bytes, n);
        *(leanc_end *)(place + n) = *(leanc_end *)kept;
    }
}

static void __VERIFIER_leanc_store_unknown_size(char *dst, const char *bytes, __CPROVER_size_t n, int way)
{
__CPROVER_HIDE:;
    char kept[__VERIFIER_leanc_kept_bytes(way)];
    __VERIFIER_leanc_before_store(kept, dst, n, way);
    if (way == leanc_exact_store) {
        __CPROVER_array_replace(dst, bytes);
    } else if (way != leanc_through_the_window) {
        __CPROVER_array_replace(dst + __VERIFIER_leanc_zero_symex_does_not_know(), bytes);
    }
    __VERIFIER_leanc_after_store(kept, dst, bytes, n, way);
}

static void __VERIFIER_leanc_store_into_a_named_object(char *dst, const char *bytes, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    const char *object = __VERIFIER_leanc_zero_symex_does_not_know() ? (const char *)0 : dst;
    if (object != (const char *)0) {
        int way = __VERIFIER_leanc_way(dst);
        if (way == leanc_with_both_ends && leanc_every_named_object_fits) {
            way = leanc_through_the_window;
        }
        __VERIFIER_leanc_store_unknown_size(dst, bytes, n, way);
    }
}

static void __VERIFIER_leanc_store(char *dst, const char *bytes, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    if (__VERIFIER_leanc_known_offset(bytes + n + *dst * 0)) {
        __CPROVER_bool is_exact = __VERIFIER_leanc_one_object(dst) &&
                                  !__VERIFIER_leanc_cuts_a_member(__CPROVER_OBJECT_SIZE(dst), __CPROVER_POINTER_OFFSET(dst), n);
        __CPROVER_array_replace(is_exact ? dst : dst + __VERIFIER_leanc_zero_symex_does_not_know(), bytes);
    } else if (!leanc_blocks_apart) {
        __VERIFIER_leanc_store_unknown_size(dst, bytes, n, __VERIFIER_leanc_way(dst));
    } else if (!__CPROVER_DYNAMIC_OBJECT(dst)) {
        if (!__CPROVER_same_object(dst, __CPROVER_memory)) {
            __VERIFIER_leanc_store_into_a_named_object(dst, bytes, n);
        }
    } else {
        __VERIFIER_leanc_store_into_a_block(dst, bytes, n);
    }
}

static void __VERIFIER_leanc_keep_bytes(char *moved, const char *old)
{
__CPROVER_HIDE:;
    __CPROVER_size_t size = __CPROVER_OBJECT_SIZE(old);
    if (__VERIFIER_leanc_known_size(moved) && __VERIFIER_leanc_known_size(old) && __CPROVER_OBJECT_SIZE(moved) <= size) {
        __VERIFIER_leanc_load(moved, old);
    } else if (__VERIFIER_leanc_one_object(old)) {
        __CPROVER_array_replace(moved, old);
    } else {
        size = __VERIFIER_leanc_size(size);
        char bytes[size];
        __VERIFIER_leanc_load(bytes, old);
        __CPROVER_array_replace(moved, bytes);
    }
}

static void __VERIFIER_leanc_make_arbitrary(void *dst, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    n = __VERIFIER_leanc_size(n);
    char leanc_any_bytes[n];
    __VERIFIER_leanc_store(dst, leanc_any_bytes, n);
}

static void __VERIFIER_leanc_after_havoc(char *kept, char *dst, __CPROVER_size_t n, int way)
{
__CPROVER_HIDE:;
    n = __VERIFIER_leanc_size(n);
    char leanc_any_bytes[n];
    __VERIFIER_leanc_after_store(kept, dst, leanc_any_bytes, n, way);
}

#line 1 "<builtin-library-leanc_known_object>"
static __CPROVER_bool leanc_never_set;

static void __VERIFIER_leanc_known_object(const char *pointer)
{
__CPROVER_HIDE:;
    __CPROVER_bool is_known = !__CPROVER_same_object(pointer, __CPROVER_memory);
    if (leanc_never_set || !__VERIFIER_leanc_known_offset(pointer - __CPROVER_POINTER_OFFSET(pointer))) {
        const char *first = pointer, *second = pointer;
        is_known = is_known && (!__CPROVER_w_ok(pointer, 1) || *first == *second);
    }
    __CPROVER_assert(is_known, "no known object behind the pointer that a memory function writes through");
}

#line 1 "<builtin-library-leanc_no_typed_blocks>"
static void __VERIFIER_leanc_note_block(const char *block, __CPROVER_size_t size)
{
}

static void __VERIFIER_leanc_store_into_a_block(char *dst, const char *bytes, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __VERIFIER_leanc_store_unknown_size(dst, bytes, n, __VERIFIER_leanc_way_among(dst, 1));
}

#line 1 "<builtin-library-leanc_noted_typed_blocks>"
static int leanc_typed_blocks;
static __CPROVER_size_t leanc_typed_block[8];

static __CPROVER_bool __VERIFIER_leanc_symex_knows(__CPROVER_size_t value)
{
__CPROVER_HIDE:;
    char probe[1];
    return __VERIFIER_leanc_known_offset(probe + value);
}

static __CPROVER_bool __VERIFIER_leanc_same_type(const char *block, const char *bytes)
{
__CPROVER_HIDE:;
    __CPROVER_bool is_equal = __CPROVER_array_equal(block, bytes);
    return !__VERIFIER_leanc_symex_knows(is_equal);
}

static void __VERIFIER_leanc_note_block(const char *block, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    if (__VERIFIER_leanc_symex_knows(size) && size != 0) {
        char leanc_any_chars[size];
        unsigned char leanc_any_bytes[size];
        if (!__VERIFIER_leanc_same_type(block, leanc_any_chars) && !__VERIFIER_leanc_same_type(block, (const char *)leanc_any_bytes)) {
            if (leanc_typed_blocks < 8) {
                leanc_typed_block[leanc_typed_blocks] = (__CPROVER_size_t)block;
            }
            leanc_typed_blocks++;
        }
    }
}

static __CPROVER_bool __VERIFIER_leanc_symex_knows_the_typed_blocks(void)
{
__CPROVER_HIDE:;
    return __VERIFIER_leanc_symex_knows(leanc_typed_blocks) && leanc_typed_blocks <= 8 &&
           __VERIFIER_leanc_symex_knows(
               __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[0]) + __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[1]) +
               __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[2]) + __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[3]) +
               __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[4]) + __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[5]) +
               __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[6]) + __CPROVER_DYNAMIC_OBJECT((const char *)leanc_typed_block[7]));
}

static void __VERIFIER_leanc_store_into_a_block(char *dst, const char *bytes, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    if (!__VERIFIER_leanc_symex_knows_the_typed_blocks()) {
        __VERIFIER_leanc_store_unknown_size(dst, bytes, n, __VERIFIER_leanc_way_among(dst, 0));
    } else if (__CPROVER_same_object(dst, (const char *)leanc_typed_block[0]) || __CPROVER_same_object(dst, (const char *)leanc_typed_block[1]) ||
               __CPROVER_same_object(dst, (const char *)leanc_typed_block[2]) || __CPROVER_same_object(dst, (const char *)leanc_typed_block[3]) ||
               __CPROVER_same_object(dst, (const char *)leanc_typed_block[4]) || __CPROVER_same_object(dst, (const char *)leanc_typed_block[5]) ||
               __CPROVER_same_object(dst, (const char *)leanc_typed_block[6]) || __CPROVER_same_object(dst, (const char *)leanc_typed_block[7])) {
        if (__VERIFIER_leanc_symex_knows(__VERIFIER_leanc_one_object(dst))) {
            __VERIFIER_leanc_store_unknown_size(dst, bytes, n, __VERIFIER_leanc_way_among(dst, 0));
        } else {
            __CPROVER_assert(0, "no known object behind the pointer that a memory function writes through");
        }
    } else {
        __VERIFIER_leanc_store_unknown_size(dst, bytes, n, __VERIFIER_leanc_way_among(dst, 1));
    }
}

#line 1 "<builtin-library-leanc_unknown_typed_blocks>"
static void __VERIFIER_leanc_note_block(const char *block, __CPROVER_size_t size)
{
}

static void __VERIFIER_leanc_store_into_a_block(char *dst, const char *bytes, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __VERIFIER_leanc_store_unknown_size(dst, bytes, n, __VERIFIER_leanc_way_among(dst, 0));
}

#line 1 "<builtin-library-__VERIFIER_hidden_place>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer"
#pragma CPROVER check disable "pointer-primitive"
#pragma CPROVER check disable "pointer-overflow"
const void *__VERIFIER_hidden_place(const void *place)
{
__CPROVER_HIDE:;
    unsigned char leanc_any_byte;
    return (const char *)place + ((leanc_any_byte & 1) == 2);
}
#pragma CPROVER check pop

#line 1 "<builtin-library-__VERIFIER_quotientf>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "div-by-zero"
#pragma CPROVER check disable "float-overflow"
#pragma CPROVER check disable "nan"
float __VERIFIER_quotientf(float dividend, float divisor, float quotient)
{
__CPROVER_HIDE:;
    static char probe[2];
    const char *place = probe + (dividend != divisor), *same_place = place;
    return __CPROVER_array_equal(place, same_place) ? (float)((double)dividend / (double)divisor) : quotient;
}
#pragma CPROVER check pop

#line 1 "<builtin-library-__VERIFIER_quotient>"
#pragma CPROVER check push
#pragma CPROVER check disable "pointer-overflow"
#pragma CPROVER check disable "div-by-zero"
#pragma CPROVER check disable "float-overflow"
#pragma CPROVER check disable "nan"
double __VERIFIER_quotient(double dividend, double divisor, double quotient)
{
__CPROVER_HIDE:;
    static char probe[2];
    const char *place = probe + (dividend != divisor), *same_place = place;
    return __CPROVER_array_equal(place, same_place) ? (double)((__float128)dividend / (__float128)divisor) : quotient;
}
#pragma CPROVER check pop

#line 1 "<builtin-library-isalnum>"
static int leanc_character_class(int c, int bit);

int isalnum(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isalnum argument is EOF or an unsigned char");
    return leanc_character_class(c, 8);
}

#line 1 "<builtin-library-isalpha>"
static int leanc_character_class(int c, int bit);

int isalpha(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isalpha argument is EOF or an unsigned char");
    return leanc_character_class(c, 1024);
}

#line 1 "<builtin-library-isblank>"
static int leanc_character_class(int c, int bit);

int isblank(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isblank argument is EOF or an unsigned char");
    return leanc_character_class(c, 1);
}

#line 1 "<builtin-library-iscntrl>"
static int leanc_character_class(int c, int bit);

int iscntrl(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "iscntrl argument is EOF or an unsigned char");
    return leanc_character_class(c, 2);
}

#line 1 "<builtin-library-isdigit>"
static int leanc_character_class(int c, int bit);

int isdigit(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isdigit argument is EOF or an unsigned char");
    return leanc_character_class(c, 2048);
}

#line 1 "<builtin-library-isgraph>"
static int leanc_character_class(int c, int bit);

int isgraph(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isgraph argument is EOF or an unsigned char");
    return leanc_character_class(c, 32768);
}

#line 1 "<builtin-library-islower>"
static int leanc_character_class(int c, int bit);

int islower(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "islower argument is EOF or an unsigned char");
    return leanc_character_class(c, 512);
}

#line 1 "<builtin-library-isprint>"
static int leanc_character_class(int c, int bit);

int isprint(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isprint argument is EOF or an unsigned char");
    return leanc_character_class(c, 16384);
}

#line 1 "<builtin-library-ispunct>"
static int leanc_character_class(int c, int bit);

int ispunct(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "ispunct argument is EOF or an unsigned char");
    return leanc_character_class(c, 4);
}

#line 1 "<builtin-library-isspace>"
static int leanc_character_class(int c, int bit);

int isspace(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isspace argument is EOF or an unsigned char");
    return leanc_character_class(c, 8192);
}

#line 1 "<builtin-library-isupper>"
static int leanc_character_class(int c, int bit);

int isupper(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isupper argument is EOF or an unsigned char");
    return leanc_character_class(c, 256);
}

#line 1 "<builtin-library-isxdigit>"
static int leanc_character_class(int c, int bit);

int isxdigit(int c)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(c >= -1 && c <= 255, "isxdigit argument is EOF or an unsigned char");
    return leanc_character_class(c, 4096);
}

#line 1 "<builtin-library-__ctype_b_loc>"
static const unsigned short **leanc_character_classes(void);

const unsigned short **__ctype_b_loc(void)
{
__CPROVER_HIDE:;
    return leanc_character_classes();
}

#line 1 "<builtin-library-leanc_character_class>"
static const unsigned short leanc_classes[257] = {
    0,
    2, 2, 2, 2, 2, 2, 2, 2, 2, 8195, 8194, 8194, 8194, 8194, 2, 2,
    2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
    24577, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156, 49156,
    55304, 55304, 55304, 55304, 55304, 55304, 55304, 55304, 55304, 55304, 49156, 49156, 49156, 49156, 49156, 49156,
    49156, 54536, 54536, 54536, 54536, 54536, 54536, 50440, 50440, 50440, 50440, 50440, 50440, 50440, 50440, 50440,
    50440, 50440, 50440, 50440, 50440, 50440, 50440, 50440, 50440, 50440, 50440, 49156, 49156, 49156, 49156, 49156,
    49156, 54792, 54792, 54792, 54792, 54792, 54792, 50696, 50696, 50696, 50696, 50696, 50696, 50696, 50696, 50696,
    50696, 50696, 50696, 50696, 50696, 50696, 50696, 50696, 50696, 50696, 50696, 49156, 49156, 49156, 49156, 2,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
};
static const unsigned short *const leanc_class_of_zero = leanc_classes + 1;

static const unsigned short **leanc_character_classes(void)
{
__CPROVER_HIDE:;
    return (const unsigned short **)&leanc_class_of_zero;
}

static int leanc_character_class(int c, int bit)
{
__CPROVER_HIDE:;
    int leanc_any_magnitude;
    __CPROVER_assume(leanc_any_magnitude > 0);
    return leanc_class_of_zero[c] & bit ? leanc_any_magnitude : 0;
}

#line 1 "<builtin-library-strtol>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

long strtol(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtol base is 0 or 2 to 36");
    return leanc_string_to_number(nptr, endptr, base, 0, 9223372036854775807ul, 0);
}

#line 1 "<builtin-library-__isoc23_strtol>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

long __isoc23_strtol(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtol base is 0 or 2 to 36");
    return leanc_string_to_number(nptr, endptr, base, 1, 9223372036854775807ul, 0);
}

#line 1 "<builtin-library-strtoll>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

long long strtoll(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtoll base is 0 or 2 to 36");
    return leanc_string_to_number(nptr, endptr, base, 0, 9223372036854775807ul, 0);
}

#line 1 "<builtin-library-__isoc23_strtoll>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

long long __isoc23_strtoll(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtoll base is 0 or 2 to 36");
    return leanc_string_to_number(nptr, endptr, base, 1, 9223372036854775807ul, 0);
}

#line 1 "<builtin-library-strtoul>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

unsigned long strtoul(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtoul base is 0 or 2 to 36");
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
    return (unsigned long)leanc_string_to_number(nptr, endptr, base, 0, 18446744073709551615ul, 0);
#pragma CPROVER check pop
}

#line 1 "<builtin-library-__isoc23_strtoul>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

unsigned long __isoc23_strtoul(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtoul base is 0 or 2 to 36");
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
    return (unsigned long)leanc_string_to_number(nptr, endptr, base, 1, 18446744073709551615ul, 0);
#pragma CPROVER check pop
}

#line 1 "<builtin-library-strtoull>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

unsigned long long strtoull(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtoull base is 0 or 2 to 36");
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
    return (unsigned long long)leanc_string_to_number(nptr, endptr, base, 0, 18446744073709551615ul, 0);
#pragma CPROVER check pop
}

#line 1 "<builtin-library-__isoc23_strtoull>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

unsigned long long __isoc23_strtoull(const char *nptr, char **endptr, int base)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(base == 0 || (base >= 2 && base <= 36), "strtoull base is 0 or 2 to 36");
#pragma CPROVER check push
#pragma CPROVER check disable "conversion"
    return (unsigned long long)leanc_string_to_number(nptr, endptr, base, 1, 18446744073709551615ul, 0);
#pragma CPROVER check pop
}

#line 1 "<builtin-library-atoi>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

int atoi(const char *nptr)
{
__CPROVER_HIDE:;
    return (int)leanc_string_to_number(nptr, (char **)0, 10, 0, 2147483647ul, 1);
}

#line 1 "<builtin-library-atol>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

long atol(const char *nptr)
{
__CPROVER_HIDE:;
    return leanc_string_to_number(nptr, (char **)0, 10, 0, 9223372036854775807ul, 1);
}

#line 1 "<builtin-library-atoll>"
static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit);

long long atoll(const char *nptr)
{
__CPROVER_HIDE:;
    return leanc_string_to_number(nptr, (char **)0, 10, 0, 9223372036854775807ul, 1);
}

#line 1 "<builtin-library-div>"
typedef struct { int quot; int rem; } leanc_div_t;

leanc_div_t div(int numer, int denom)
{
__CPROVER_HIDE:;
    leanc_div_t divided = {numer / denom, numer % denom};
    return divided;
}

#line 1 "<builtin-library-ldiv>"
typedef struct { long quot; long rem; } leanc_ldiv_t;

leanc_ldiv_t ldiv(long numer, long denom)
{
__CPROVER_HIDE:;
    leanc_ldiv_t divided = {numer / denom, numer % denom};
    return divided;
}

#line 1 "<builtin-library-lldiv>"
typedef struct { long long quot; long long rem; } leanc_lldiv_t;

leanc_lldiv_t lldiv(long long numer, long long denom)
{
__CPROVER_HIDE:;
    leanc_lldiv_t divided = {numer / denom, numer % denom};
    return divided;
}

#line 1 "<builtin-library-leanc_string_to_number>"
enum { leanc_before_the_sign, leanc_before_the_digits, leanc_after_a_zero, leanc_among_the_digits };

static void leanc_library_range_error(void);

static long leanc_string_to_number(
    const char *nptr, char **endptr, int base, __CPROVER_bool binary, unsigned long most, __CPROVER_bool must_fit)
{
__CPROVER_HIDE:;
#pragma CPROVER check push
#pragma CPROVER check disable "unsigned-overflow"
#pragma CPROVER check disable "conversion"
    unsigned long number = 0, largest = base != 0 ? 18446744073709551615ul / (unsigned long)base : 0;
    __CPROVER_size_t at = 0, end = 0;
    int place = leanc_before_the_sign, radix = base;
    __CPROVER_bool is_negative = 0, overflows = 0;
    for (;;) {
        int c = nptr[at++];
        int digit = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'z' ? c - 'a' + 10 : c >= 'A' && c <= 'Z' ? c - 'A' + 10 : 36;
        if (place == leanc_before_the_sign) {
            if (c == ' ' || (c >= '\t' && c <= '\r')) {
                continue;
            }
            place = leanc_before_the_digits;
            if (c == '-' || c == '+') {
                is_negative = c == '-';
                continue;
            }
        }
        if (digit == 36) {
            break;
        }
        if (place == leanc_after_a_zero && (base == 0 || base == 16) && digit == 33) {
            radix = 16;
            largest = base == 0 ? 18446744073709551615ul / 16 : largest;
            place = leanc_among_the_digits;
            continue;
        }
        if (place == leanc_after_a_zero && binary && (base == 0 || base == 2) && digit == 11) {
            radix = 2;
            largest = base == 0 ? 18446744073709551615ul / 2 : largest;
            place = leanc_among_the_digits;
            continue;
        }
        if (place == leanc_before_the_digits && base == 0) {
            radix = digit == 0 ? 8 : 10;
            largest = digit == 0 ? 18446744073709551615ul / 8 : 18446744073709551615ul / 10;
        }
        if (digit >= radix) {
            break;
        }
        place = place == leanc_before_the_digits && digit == 0 ? leanc_after_a_zero : leanc_among_the_digits;
        unsigned long scaled = base != 0 ? number * base : radix == 10 ? number * 10 : radix == 16 ? number << 4 : radix == 8 ? number << 3 : number << 1;
        overflows = overflows || number > largest || scaled > 18446744073709551615ul - digit;
        number = scaled + digit;
        end = at;
    }
    if (endptr != (char **)0) {
        __CPROVER_assert(
            !__CPROVER_same_object(endptr, nptr) || (const char *)(endptr + 1) <= nptr || (const char *)endptr >= nptr + at,
            "the end pointer of a string to number function lies outside the string");
        *endptr = (char *)nptr + end;
    }
    most += is_negative && most != 18446744073709551615ul;
    if (overflows || number > most) {
        __CPROVER_assert(!must_fit, "the number that atoi, atol or atoll reads fits the type of the result");
        leanc_library_range_error();
        return (long)most;
    }
    return (long)(is_negative ? -number : number);
#pragma CPROVER check pop
}

#line 1 "<builtin-library-leanc_range_error_unread>"
static void leanc_library_range_error(void)
{
}

#line 1 "<builtin-library-leanc_range_error_noted>"
int *__errno_location(void);

static void leanc_library_range_error(void)
{
__CPROVER_HIDE:;
    *__errno_location() = 34;
}
