/* The functions of <ctype.h>, those that read a number from a string, and div(), natively and in CBMC, against one reference. */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

#ifdef __CPROVER__
#define AGREE(condition, text) __CPROVER_assert((condition), text)
#else
#include <stdio.h>
static int disagreements;
#define AGREE(condition, text) ((condition) ? (void)0 : (void)(disagreements++, fprintf(stderr, "%s\n", text)))
#endif

enum { UNTOUCHED = 7 };
long c17_strtol(const char *, char **, int) __asm__("strtol");
long long c17_strtoll(const char *, char **, int) __asm__("strtoll");
unsigned long c17_strtoul(const char *, char **, int) __asm__("strtoul");
unsigned long long c17_strtoull(const char *, char **, int) __asm__("strtoull");

struct number {
    unsigned __int128 size;
    int is_negative;
    size_t end;
};

static int digit_of(char c)
{
    int low = c >= 'A' && c <= 'Z' ? c + 32 : c;
    return low >= '0' && low <= '9' ? low - '0' : low >= 'a' && low <= 'z' ? low - 87 : 99;
}

static struct number read_number(const char *text, int base, int is_c23)
{
    struct number read = {0, 0, 0};
    size_t at = 0, start;
    while (text[at] == ' ' || text[at] == '\t' || text[at] == '\n' || text[at] == '\v' || text[at] == '\f' || text[at] == '\r') {
        at++;
    }
    if (text[at] == '+' || text[at] == '-') {
        read.is_negative = text[at] == '-';
        at++;
    }
    int is_marked = text[at] == '0' && (text[at + 1] == 'x' || text[at + 1] == 'X') && digit_of(text[at + 2]) < 16;
    int is_binary = is_c23 && text[at] == '0' && (text[at + 1] == 'b' || text[at + 1] == 'B') && digit_of(text[at + 2]) < 2;
    if (is_marked && (base == 0 || base == 16)) {
        at += 2;
        base = 16;
    } else if (is_binary && (base == 0 || base == 2)) {
        at += 2;
        base = 2;
    } else if (base == 0) {
        base = text[at] == '0' ? 8 : 10;
    }
    for (start = at; digit_of(text[at]) < base; at++) {
        if (read.size < (unsigned __int128)1 << 100) {
            read.size = read.size * base + digit_of(text[at]);
        }
    }
    read.end = at == start ? 0 : at;
    return read;
}

#define CHECK_NUMBER(type, function, most, is_c23) do { \
    struct number read = read_number(text, base, is_c23); \
    unsigned long limit = (unsigned long)(most) + (read.is_negative && (most) == LONG_MAX); \
    int is_large = read.size > limit; \
    unsigned long size = is_large ? limit : (unsigned long)read.size; \
    char *end = NULL; \
    errno = UNTOUCHED; \
    type value = function(text, &end, base); \
    AGREE(value == (type)(read.is_negative && !(is_large && (most) != LONG_MAX) ? 0 - size : size), #function " value"); \
    AGREE(errno == (is_large ? ERANGE : UNTOUCHED), #function " errno"); \
    AGREE(end == text + read.end, #function " end"); \
} while (0)

static void check_numbers(const char *text, int base, int which)
{
    switch (which) {
    case 0: CHECK_NUMBER(long, c17_strtol, LONG_MAX, 0); break;
    case 1: CHECK_NUMBER(long, strtol, LONG_MAX, 1); break;
    case 2: CHECK_NUMBER(long long, c17_strtoll, LONG_MAX, 0); break;
    case 3: CHECK_NUMBER(long long, strtoll, LONG_MAX, 1); break;
    case 4: CHECK_NUMBER(unsigned long, c17_strtoul, ULONG_MAX, 0); break;
    case 5: CHECK_NUMBER(unsigned long, strtoul, ULONG_MAX, 1); break;
    case 6: CHECK_NUMBER(unsigned long long, c17_strtoull, ULONG_MAX, 0); break;
    case 7: CHECK_NUMBER(unsigned long long, strtoull, ULONG_MAX, 1); break;
    }
}

static void check_decimals(const char *text)
{
    struct number read = read_number(text, 10, 0);
    long value = (long)(read.is_negative ? 0 - (unsigned long)read.size : (unsigned long)read.size);
    errno = UNTOUCHED;
    if (read.size <= (unsigned)INT_MAX + read.is_negative) {
        AGREE(atoi(text) == value, "atoi");
    }
    if (read.size <= (unsigned long)LONG_MAX + read.is_negative) {
        AGREE(atol(text) == value && atoll(text) == value, "atol");
        AGREE(c17_strtol(text, NULL, 10) == value, "strtol without an end pointer");
    }
    AGREE(errno == UNTOUCHED, "errno after a number in range");
}

static int among(int c, const char *characters)
{
    return c > 0 && c < 128 && strchr(characters, c) != NULL;
}

#define CHECK_CLASS(name, bit, belongs) do { \
    AGREE(name(c) == ((belongs) ? (bit) : 0), #name " macro"); \
    AGREE(((name)(c) != 0) == (belongs), #name); \
    AGREE((name)(c) >= 0, #name " sign"); \
} while (0)

static void check_character(int c)
{
    int is_digit = c >= '0' && c <= '9', is_upper = c >= 'A' && c <= 'Z', is_lower = c >= 'a' && c <= 'z';
    int is_letter = is_upper || is_lower, is_shown = c >= 33 && c <= 126;
    CHECK_CLASS(isdigit, _ISdigit, is_digit);
    CHECK_CLASS(isupper, _ISupper, is_upper);
    CHECK_CLASS(islower, _ISlower, is_lower);
    CHECK_CLASS(isalpha, _ISalpha, is_letter);
    CHECK_CLASS(isalnum, _ISalnum, is_letter || is_digit);
    CHECK_CLASS(isxdigit, _ISxdigit, is_digit || among(c, "abcdefABCDEF"));
    CHECK_CLASS(isspace, _ISspace, among(c, " \t\n\v\f\r"));
    CHECK_CLASS(isblank, _ISblank, among(c, " \t"));
    CHECK_CLASS(iscntrl, _IScntrl, (c >= 0 && c < 32) || c == 127);
    CHECK_CLASS(isgraph, _ISgraph, is_shown);
    CHECK_CLASS(isprint, _ISprint, is_shown || c == ' ');
    CHECK_CLASS(ispunct, _ISpunct, is_shown && !is_letter && !is_digit);
    AGREE(tolower(c) == (is_upper ? c + 32 : c), "tolower");
    AGREE(toupper(c) == (is_lower ? c - 32 : c), "toupper");
}

static void check_quotients(long a, long b)
{
    int i = (int)a, j = (int)b;
    if (j != 0 && !(i == INT_MIN && j == -1)) {
        div_t of_int = div(i, j);
        AGREE(of_int.quot == i / j && of_int.rem == i % j, "div");
    }
    if (b != 0 && !(a == LONG_MIN && b == -1)) {
        ldiv_t of_long = ldiv(a, b);
        lldiv_t of_long_long = lldiv(a, b);
        AGREE(of_long.quot == a / b && of_long.rem == a % b, "ldiv");
        AGREE(of_long_long.quot == a / b && of_long_long.rem == a % b, "lldiv");
    }
}

#ifdef __CPROVER__
#ifndef PART
#define PART 0
#endif
int nondet_int(void);
char nondet_char(void);

int main(void)
{
    int c = nondet_int();
    __CPROVER_assume(c >= -1 && c <= 255);
    char text[7] = {nondet_char(), nondet_char(), nondet_char(), nondet_char()};
    char decimal[22] = "+922337203685477580??", hexadecimal[21] = "-0xfffffffffffffff?";
    decimal[0] = hexadecimal[0] = nondet_char();
    decimal[19] = nondet_char();
    decimal[20] = nondet_char();
    hexadecimal[3] = nondet_char();
    hexadecimal[18] = nondet_char();
    switch (PART) {
    case 0: check_character(c); break;
    case 1: check_quotients(c - 128, 7 - c % 16); break;
    case 2: check_decimals(text); break;
    case 3: check_decimals(decimal); break;
    case 4: check_numbers(text, 10, 0); break;
    case 5: check_numbers(text, 0, 1); break;
    case 6: check_numbers(text, 36, 2); break;
    case 7: check_numbers(text, 2, 3); break;
    case 8: check_numbers(text, 16, 4); break;
    case 9: check_numbers(decimal, 10, 0); break;
    case 10: check_numbers(decimal, 10, 5); break;
    case 11: check_numbers(hexadecimal, 0, 6); break;
    case 12: check_numbers(hexadecimal, 16, 7); break;
    }
    return 0;
}
#else
static const char letters[] = {0, ' ', '\r', 14, '-', '+', '0', '1', '9', 'x', 'B', 'f', 'Z', (char)0xff};
enum { LETTERS = sizeof letters, TEXTS = LETTERS * LETTERS * LETTERS * LETTERS };

static void check_everywhere(const char *text, int base)
{
    for (int which = 0; which < 8; which++) {
        check_numbers(text, base, which);
    }
}

int main(void)
{
    static const char *const large[] = {
        "2147483647", "-2147483648", "9223372036854775807", "9223372036854775808", "-9223372036854775808", "-9223372036854775809",
        "18446744073709551615", "18446744073709551616", "-18446744073709551615", "  -18446744073709551616", "0x7fffffffffffffff",
        "0xFFFFFFFFFFFFFFFFg", "-0x8000000000000000", "0x10000000000000000", "01777777777777777777777", "02000000000000000000000",
        "0b1111111111111111111111111111111111111111111111111111111111111111", "zzzzzzzzzzzz", "3w5e11264sgsf", "3w5e11264sgsg",
        "99999999999999999999999999999999999999999999999x", "+ 1", "1 ", "0x", "-0X", "0b", "0b2", "0xg", "00x1",
    };
    static const long numbers[] = {LONG_MIN, INT_MIN, -7, -1, 0, 1, 3, 10, INT_MAX, LONG_MAX};
    for (int c = -1; c <= 255; c++) {
        check_character(c);
    }
    for (int index = 0; index < TEXTS; index++) {
        char text[7] = {0};
        for (int at = 0, rest = index; at < 4; at++, rest /= LETTERS) {
            text[at] = letters[rest % LETTERS];
        }
        check_decimals(text);
        check_everywhere(text, index % 2 ? 0 : 16);
        check_everywhere(text, index % 36 == 1 ? 0 : index % 36 == 0 ? 36 : index % 36);
    }
    for (size_t i = 0; i < sizeof large / sizeof *large; i++) {
        char text[100] = {0};
        strcpy(text, large[i]);
        check_decimals(text);
        for (int base = 0; base <= 36; base++) {
            check_everywhere(text, base == 1 ? 0 : base);
        }
    }
    for (size_t i = 0; i < sizeof numbers / sizeof *numbers; i++) {
        for (size_t j = 0; j < sizeof numbers / sizeof *numbers; j++) {
            check_quotients(numbers[i], numbers[j]);
        }
    }
    return disagreements != 0;
}
#endif
