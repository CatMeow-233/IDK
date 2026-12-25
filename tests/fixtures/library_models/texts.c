/* sprintf and snprintf against one reference, natively and in CBMC: every byte of the buffer and the result. */
#define _GNU_SOURCE
#include <limits.h>
#include <stdio.h>
#include <string.h>

#ifdef __CPROVER__
#define AGREE(condition, text) __CPROVER_assert((condition), text)
enum { ROOM = 20 };
#else
enum { ROOM = 40 };
static int disagreements;
#define AGREE(condition, text) ((condition) ? (void)0 : (void)(disagreements++, fprintf(stderr, "%s\n", text)))
#endif

enum { FILL = 'x', UNLIMITED = -1 };
enum { LEFT = 1, ZEROS = 2, PLUS = 4, PREFIX = 8, UPPER = 16 };

struct written {
    char bytes[ROOM];
    int length;
};

static void add(struct written *out, char c)
{
    if (out->length < ROOM) {
        out->bytes[out->length] = c;
    }
    out->length++;
}

static void pad(struct written *out, char c, int count)
{
    for (; count > 0; count--) {
        add(out, c);
    }
}

static void add_number(struct written *out, unsigned value, int negative, unsigned base, int flags, int width, int precision)
{
    char back[11];
    int digits = 0;
    for (unsigned rest = value; rest != 0 || (digits == 0 && precision != 0); rest /= base) {
        unsigned digit = rest % base;
        back[digits++] = (char)(digit < 10 ? '0' + digit : (flags & UPPER ? 'A' : 'a') + digit - 10);
    }
    int before = negative || (flags & PLUS) ? 1 : (flags & PREFIX) && value != 0 ? 2 : 0;
    int zeros = precision > digits ? precision - digits : 0;
    if ((flags & ZEROS) && precision == UNLIMITED && width > before + digits) {
        zeros = width - before - digits;
    }
    int columns = before + zeros + digits;
    pad(out, ' ', flags & LEFT ? 0 : width - columns);
    if (before == 1) {
        add(out, negative ? '-' : '+');
    } else if (before == 2) {
        add(out, '0');
        add(out, flags & UPPER ? 'X' : 'x');
    }
    pad(out, '0', zeros);
    for (int at = digits; at > 0; at--) {
        add(out, back[at - 1]);
    }
    pad(out, ' ', flags & LEFT ? width - columns : 0);
}

static void add_signed(struct written *out, int value, int flags, int width, int precision)
{
    add_number(out, value < 0 ? 0u - (unsigned)value : (unsigned)value, value < 0, 10, flags, width, precision);
}

static void add_text(struct written *out, const char *text, int flags, int width, int precision)
{
    int length = 0;
    while (length != precision && text[length] != 0) {
        length++;
    }
    pad(out, ' ', flags & LEFT ? 0 : width - length);
    for (int at = 0; at < length; at++) {
        add(out, text[at]);
    }
    pad(out, ' ', flags & LEFT ? width - length : 0);
}

static void fill(char *out)
{
    for (int i = 0; i < ROOM; i++) {
        out[i] = FILL;
    }
}

static void same(const char *out, size_t n, int result, const struct written *expected)
{
    size_t last = (size_t)expected->length < n ? (size_t)expected->length : n - 1;
    AGREE(result == expected->length, "the result is the length of the whole text");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (n == 0 || i > last ? FILL : i == last ? 0 : expected->bytes[i]), "the bytes of the buffer");
    }
}

#define WRITTEN(n, format, ...)                                                  \
    do {                                                                         \
        char out[ROOM];                                                          \
        fill(out);                                                               \
        int result = snprintf(out, n, format, __VA_ARGS__);                      \
        same(out, n, result, &expected);                                         \
        AGREE(snprintf(NULL, 0, format, __VA_ARGS__) == expected.length, "NULL"); \
        fill(out);                                                               \
        result = sprintf(out, format, __VA_ARGS__);                              \
        same(out, ROOM, result, &expected);                                      \
    } while (0)

static void check_signed(int value, size_t n)
{
    struct written expected = {{0}, 0};
    add(&expected, '<');
    add_signed(&expected, value, 0, 0, UNLIMITED);
    add(&expected, '>');
    WRITTEN(n, "<%d>", value);
}

static void check_padding(int value, size_t n, int width, int precision)
{
    struct written expected = {{0}, 0};
    add_signed(&expected, value, ZEROS | PLUS, 5, UNLIMITED);
    add(&expected, '%');
    add_signed(&expected, value, width < 0 ? LEFT : 0, width < 0 ? -width : width, precision < 0 ? UNLIMITED : precision);
    WRITTEN(n, "%+05d%%%*.*i", value, width, precision, value);
}

static void check_bases(unsigned value, size_t n)
{
    struct written hexadecimal = {{0}, 0}, octal = {{0}, 0};
    add_number(&hexadecimal, value, 0, 16, PREFIX | UPPER | LEFT, 11, UNLIMITED);
    add_number(&hexadecimal, value & 255, 0, 16, 0, 0, 2);
    add_number(&octal, value, 0, 8, 0, 3, UNLIMITED);
    struct written expected = hexadecimal;
    WRITTEN(n, "%#-11X%.2hhx", value, value);
    expected = octal;
    WRITTEN(n, "%3o", value);
}

static void check_narrow(int value, size_t n)
{
    struct written expected = {{0}, 0};
    add_signed(&expected, (signed char)value, 0, 0, UNLIMITED);
    add(&expected, ',');
    add_number(&expected, (unsigned short)value, 0, 10, 0, 0, UNLIMITED);
    add(&expected, ',');
    add(&expected, (char)value);
    add(&expected, ',');
    add_signed(&expected, value, 0, 0, UNLIMITED);
    WRITTEN(n, "%hhd,%hu,%c,%ld", value, (unsigned)value, value, (long)value);
}

static void check_strings(const char *text, size_t n, int precision)
{
    struct written expected = {{0}, 0};
    add_text(&expected, text, 0, 4, UNLIMITED);
    add_text(&expected, text, LEFT, 3, precision < 0 ? UNLIMITED : precision);
    add_text(&expected, "\303\251", 0, 0, UNLIMITED);
    add_text(&expected, text, 0, 0, 2);
    WRITTEN(n, "%4s%-3.*s\303\251%.2s", text, precision, text, text);
}

#ifdef __CPROVER__
int nondet_int(void);
char nondet_char(void);
size_t nondet_size_t(void);

int main(void)
{
    int value = nondet_int(), small = nondet_int(), precision = nondet_int();
    char text[4] = {nondet_char(), nondet_char(), nondet_char(), 0};
    size_t n = nondet_size_t();
    __CPROVER_assume(n <= ROOM && small > -20 && small < 120 && precision >= -1 && precision <= 4);
    switch (CASE) {
    case 0: check_signed(small, n); break;
    case 1: check_padding(small, n, 6, 3); break;
    case 2: check_padding(small, n, -6, -1); break;
    case 3: check_bases((unsigned)value, n); break;
    case 4: check_narrow(small, n); break;
    case 5: check_strings(text, n, precision); break;
    }
    return 0;
}
#else
int main(void)
{
    static const int values[] = {INT_MIN, INT_MIN + 1, -100000, -1000, -999, -10, -9, -1, 0, 1, 7, 9, 10, 99, 100, 4095, 65535, 65536, INT_MAX};
    static const char *const texts[] = {"", "a", "ab", "abc", "\377\1"};
    for (size_t n = 0; n <= ROOM; n++) {
        for (size_t v = 0; v < sizeof values / sizeof *values; v++) {
            int value = values[v];
            check_signed(value, n);
            check_bases((unsigned)value, n);
            check_narrow(value % 1000, n);
            for (int width = -12; width <= 12; width++) {
                for (int precision = -2; precision <= 12; precision++) {
                    check_padding(value % 100000, n, width, precision);
                }
            }
        }
        for (int precision = -2; precision <= 4; precision++) {
            for (size_t t = 0; t < sizeof texts / sizeof *texts; t++) {
                check_strings(texts[t], n, precision);
            }
        }
    }
    return disagreements != 0;
}
#endif
