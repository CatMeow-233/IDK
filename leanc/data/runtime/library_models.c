#line 1 "<builtin-library-strcmp>"
int __VERIFIER_nondet_int(void);

int strcmp(const char *s1, const char *s2)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int magnitude = __VERIFIER_nondet_int();
    __CPROVER_assume(magnitude > 0);
    __CPROVER_size_t i = 0;
    unsigned char ch1, ch2;
    do {
        ch1 = left[i];
        ch2 = right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -magnitude : magnitude;
        }
        i++;
    } while (ch1 != 0);
    return 0;
}

#line 1 "<builtin-library-strncmp>"
int __VERIFIER_nondet_int(void);

int strncmp(const char *s1, const char *s2, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int magnitude = __VERIFIER_nondet_int();
    __CPROVER_assume(magnitude > 0);
    __CPROVER_size_t i = 0;
    unsigned char ch1, ch2;
    if (n == 0) {
        return 0;
    }
    do {
        ch1 = left[i];
        ch2 = right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -magnitude : magnitude;
        }
        i++;
    } while (ch1 != 0 && i < n);
    return 0;
}

#line 1 "<builtin-library-strcasecmp>"
int __VERIFIER_nondet_int(void);

int strcasecmp(const char *s1, const char *s2)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int magnitude = __VERIFIER_nondet_int();
    __CPROVER_assume(magnitude > 0);
    __CPROVER_size_t i = 0;
    int ch1, ch2;
    do {
        ch1 = left[i] >= 'A' && left[i] <= 'Z' ? left[i] + ('a' - 'A') : left[i];
        ch2 = right[i] >= 'A' && right[i] <= 'Z' ? right[i] + ('a' - 'A') : right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -magnitude : magnitude;
        }
        i++;
    } while (ch1 != 0);
    return 0;
}

#line 1 "<builtin-library-strncasecmp>"
int __VERIFIER_nondet_int(void);

int strncasecmp(const char *s1, const char *s2, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    const unsigned char *left = (const unsigned char *)s1, *right = (const unsigned char *)s2;
    int magnitude = __VERIFIER_nondet_int();
    __CPROVER_assume(magnitude > 0);
    __CPROVER_size_t i = 0;
    int ch1, ch2;
    if (n == 0) {
        return 0;
    }
    do {
        ch1 = left[i] >= 'A' && left[i] <= 'Z' ? left[i] + ('a' - 'A') : left[i];
        ch2 = right[i] >= 'A' && right[i] <= 'Z' ? right[i] + ('a' - 'A') : right[i];
        if (ch1 != ch2) {
            return ch1 < ch2 ? -magnitude : magnitude;
        }
        i++;
    } while (ch1 != 0 && i < n);
    return 0;
}

#line 1 "<builtin-library-memcmp>"
int __VERIFIER_nondet_int(void);

int memcmp(const void *s1, const void *s2, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(__CPROVER_r_ok(s1, n), "memcmp region 1 readable");
    __CPROVER_precondition(__CPROVER_r_ok(s2, n), "memcmp region 2 readable");
    const unsigned char *left = s1, *right = s2;
    int magnitude = __VERIFIER_nondet_int();
    __CPROVER_assume(magnitude > 0);
    for (; n != 0; n--) {
        int difference = (*left++) - (*right++);
        if (difference != 0) {
            return difference < 0 ? -magnitude : magnitude;
        }
    }
    return 0;
}

#line 1 "<builtin-library-strncat>"
char *strncat(char *dst, const char *src, __CPROVER_size_t n)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(
        __CPROVER_POINTER_OBJECT(dst) != __CPROVER_POINTER_OBJECT(src) || src >= dst + n || dst >= src + n,
        "strncat src/dst overlap");
    __CPROVER_size_t i = 0;
    while (dst[i] != 0) {
        i++;
    }
    const char *end = dst + i;
    __CPROVER_size_t j = 0;
    char ch = 1;
    for (; j < n && ch != (char)0; ++i, ++j) {
        ch = src[j];
        dst[i] = ch;
    }
    if (ch != (char)0) {
        dst[i] = '\0';
        i++;
    }
    __CPROVER_assert(
        __CPROVER_POINTER_OBJECT(dst) != __CPROVER_POINTER_OBJECT(src) || src >= dst + i || end >= src + j,
        "strncat writes into its source");
    return dst;
}

#line 1 "<builtin-library-realloc>"
static void leanc_library_errno(void);
void *malloc(__CPROVER_size_t malloc_size);
void free(void *ptr);
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);

void *realloc(void *ptr, __CPROVER_size_t malloc_size)
{
__CPROVER_HIDE:;
    __CPROVER_precondition(ptr == 0 || __CPROVER_DYNAMIC_OBJECT(ptr), "realloc argument is dynamic object");
    leanc_library_errno();
    if (ptr == 0) {
        return malloc(malloc_size);
    }
    if (malloc_size == 0) {
        free(ptr);
        if (__VERIFIER_nondet___CPROVER_bool()) {
            return (void *)0;
        }
        return malloc(0);
    }
    if (malloc_size <= __CPROVER_OBJECT_SIZE(ptr) && __VERIFIER_nondet___CPROVER_bool()) {
        return ptr;
    }
    void *moved = malloc(malloc_size);
    if (moved != (void *)0) {
        __CPROVER_array_copy(moved, ptr);
        free(ptr);
    }
    return moved;
}

#line 1 "<builtin-library-malloc>"
static void leanc_library_errno(void);
static __CPROVER_bool leanc_library_allocation_fails(__CPROVER_size_t size);
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);

void *malloc(__CPROVER_size_t malloc_size)
{
__CPROVER_HIDE:;
    leanc_library_errno();
    if (leanc_library_allocation_fails(malloc_size)) {
        return (void *)0;
    }
    void *allocated = __CPROVER_allocate(malloc_size, 0);
    __CPROVER_bool may_leak = __VERIFIER_nondet___CPROVER_bool();
    __CPROVER_memory_leak = may_leak ? allocated : __CPROVER_memory_leak;
    return allocated;
}

#line 1 "<builtin-library-calloc>"
static void leanc_library_errno(void);
static __CPROVER_bool leanc_library_allocation_fails(__CPROVER_size_t size);
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);

void *calloc(__CPROVER_size_t nmemb, __CPROVER_size_t size)
{
__CPROVER_HIDE:;
    leanc_library_errno();
    __CPROVER_size_t alloc_size;
    if (__builtin_mul_overflow(nmemb, size, &alloc_size) || leanc_library_allocation_fails(alloc_size)) {
        return (void *)0;
    }
    void *allocated = __CPROVER_allocate(alloc_size, 1);
    __CPROVER_bool may_leak = __VERIFIER_nondet___CPROVER_bool();
    __CPROVER_memory_leak = may_leak ? allocated : __CPROVER_memory_leak;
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
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);

int putchar(int c)
{
__CPROVER_HIDE:;
    leanc_library_errno();
    __CPROVER_bool error = __VERIFIER_nondet___CPROVER_bool();
    __CPROVER_bool converted = __VERIFIER_nondet___CPROVER_bool();
    return error ? -1 : converted ? (c & 255) : c;
}

#line 1 "<builtin-library-puts>"
static void leanc_library_errno(void);
int __VERIFIER_nondet_int(void);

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
    int result = __VERIFIER_nondet_int();
    __CPROVER_assume(result >= -1);
    return result;
}

#line 1 "<builtin-library-fputs>"
struct _IO_FILE;
extern struct _IO_FILE *stdout;
extern struct _IO_FILE *stderr;
static void leanc_library_errno(void);
int __VERIFIER_nondet_int(void);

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
    return __VERIFIER_nondet_int();
}

#line 1 "<builtin-library-printf>"
static void leanc_library_errno(void);
int __VERIFIER_nondet_int(void);

int printf(const char *format, ...)
{
__CPROVER_HIDE:;
    (void)*format;
    leanc_library_errno();
    return __VERIFIER_nondet_int();
}

#line 1 "<builtin-library-fprintf>"
struct _IO_FILE;
extern struct _IO_FILE *stdout;
extern struct _IO_FILE *stderr;
static void leanc_library_errno(void);
int __VERIFIER_nondet_int(void);

int fprintf(struct _IO_FILE *stream, const char *format, ...)
{
__CPROVER_HIDE:;
    (void)*format;
    if (stream != stdout && stream != stderr) {
        __CPROVER_assert(__CPROVER_r_ok(stream, 216), "fprintf stream is a FILE object");
    }
    leanc_library_errno();
    return __VERIFIER_nondet_int();
}

#line 1 "<builtin-library-leanc_errno_unread>"
static void leanc_library_errno(void)
{
}

#line 1 "<builtin-library-leanc_errno_changed>"
int *__errno_location(void);
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);
int __VERIFIER_nondet_int(void);

static void leanc_library_errno(void)
{
__CPROVER_HIDE:;
    if (__VERIFIER_nondet___CPROVER_bool()) {
        int changed = __VERIFIER_nondet_int();
        __CPROVER_assume(changed > 0);
        *__errno_location() = changed;
    }
}

#line 1 "<builtin-library-leanc_allocation_never_fails>"
static __CPROVER_bool leanc_library_allocation_fails(__CPROVER_size_t size)
{
    return 0;
}

#line 1 "<builtin-library-leanc_allocation_may_fail>"
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);

static __CPROVER_bool leanc_library_allocation_fails(__CPROVER_size_t size)
{
__CPROVER_HIDE:;
    return size > __CPROVER_max_malloc_size || __VERIFIER_nondet___CPROVER_bool();
}

#line 1 "<builtin-library-__atomic_test_and_set>"
__CPROVER_bool __VERIFIER_nondet___CPROVER_bool(void);

_Bool __atomic_test_and_set(void *ptr, int memorder)
{
__CPROVER_HIDE:;
    __CPROVER_atomic_begin();
    _Bool was_set = *(char *)ptr == 1 || (*(char *)ptr != 0 && __VERIFIER_nondet___CPROVER_bool());
    *(char *)ptr = 1;
    __CPROVER_atomic_end();
    return was_set;
}
