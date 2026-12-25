/* Lean C's models of characters and numbers, compiled as C (model_*, given with -include), against the C library itself. */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

long c17_strtol(const char *, char **, int) __asm__("strtol");
long long c17_strtoll(const char *, char **, int) __asm__("strtoll");
unsigned long c17_strtoul(const char *, char **, int) __asm__("strtoul");
unsigned long long c17_strtoull(const char *, char **, int) __asm__("strtoull");

static const char digits[] = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";
static const char letters[] = {
    ' ', '\t', '\r', '\b', 14, '-', '+', '0', '1', '7', '8', '9', 'x', 'X', 'b', 'B', 'a', 'f', 'g', 'z', 'Z', 'A',
    '/', ':', '@', '[', '`', '{', (char)0x80, (char)0xff, (char)0xa0,
};
enum { LETTERS = sizeof letters };
static unsigned long compared, differences;

static void compare(int agree, const char *function, const char *text, int base)
{
    compared++;
    if (!agree && differences++ < 20) {
        fprintf(stderr, "%s(\"%s\", %d)\n", function, text, base);
    }
}

#define COMPARE(type, model, real) do { \
    char *model_end = NULL, *real_end = NULL; \
    errno = 7; \
    type modelled = model(text, &model_end, base); \
    int model_errno = errno; \
    errno = 7; \
    type value = real(text, &real_end, base); \
    compare(modelled == value && model_end == real_end && model_errno == errno, #real, text, base); \
    errno = 7; \
    modelled = model(text, NULL, base); \
    compare(modelled == value && model_errno == errno, #real " without an end", text, base); \
} while (0)

static void check(const char *text, int base)
{
    broken_rules = 0;
    COMPARE(long, model_strtol, c17_strtol);
    COMPARE(long, model___isoc23_strtol, strtol);
    COMPARE(long long, model_strtoll, c17_strtoll);
    COMPARE(long long, model___isoc23_strtoll, strtoll);
    COMPARE(unsigned long, model_strtoul, c17_strtoul);
    COMPARE(unsigned long, model___isoc23_strtoul, strtoul);
    COMPARE(unsigned long long, model_strtoull, c17_strtoull);
    COMPARE(unsigned long long, model___isoc23_strtoull, strtoull);
    compare(broken_rules == 0, "a rule for", text, base);
}

#define BREAKS(call, argument) (broken_rules = 0, (void)(call), compare(broken_rules, #call, "", argument))

static void check_undefined_bases(int base)
{
    BREAKS(model_strtol("1", NULL, base), base); BREAKS(model___isoc23_strtol("1", NULL, base), base);
    BREAKS(model_strtoll("1", NULL, base), base); BREAKS(model___isoc23_strtoll("1", NULL, base), base);
    BREAKS(model_strtoul("1", NULL, base), base); BREAKS(model___isoc23_strtoul("1", NULL, base), base);
    BREAKS(model_strtoull("1", NULL, base), base); BREAKS(model___isoc23_strtoull("1", NULL, base), base);
}

static void check_undefined_characters(int c)
{
    BREAKS(model_isalnum(c), c); BREAKS(model_isalpha(c), c); BREAKS(model_isblank(c), c); BREAKS(model_iscntrl(c), c);
    BREAKS(model_isdigit(c), c); BREAKS(model_isgraph(c), c); BREAKS(model_islower(c), c); BREAKS(model_isprint(c), c);
    BREAKS(model_ispunct(c), c); BREAKS(model_isspace(c), c); BREAKS(model_isupper(c), c); BREAKS(model_isxdigit(c), c);
    BREAKS(model_tolower(c), c); BREAKS(model_toupper(c), c);
}

static void check_an_end_beside_the_text(const char *number, size_t offset, size_t slot)
{
    union { char text[40]; char *ends[5]; } shared;
    char *end;
    strcpy(shared.text + offset, number);
    size_t after = offset + (size_t)(c17_strtoul(number, &end, 0), end - number) + 1, start = slot * sizeof end;
    broken_rules = 0;
    (void)model_strtoul(shared.text + offset, &shared.ends[slot], 0);
    compare(broken_rules == (start < after && offset < start + sizeof end), "an end pointer beside", number, (int)(offset * 10 + slot));
}

static void check_decimal(const char *text)
{
    errno = 0;
    long value = c17_strtol(text, NULL, 10);
    int fits_a_long = errno == 0, fits_an_int = fits_a_long && value >= INT_MIN && value <= INT_MAX;
    broken_rules = 0;
    int as_int = model_atoi(text);
    compare((broken_rules == 0) == fits_an_int && (!fits_an_int || as_int == atoi(text)), "atoi", text, 10);
    broken_rules = 0;
    long as_long = model_atol(text);
    compare((broken_rules == 0) == fits_a_long && (!fits_a_long || as_long == atol(text)), "atol", text, 10);
    broken_rules = 0;
    long long as_long_long = model_atoll(text);
    compare((broken_rules == 0) == fits_a_long && (!fits_a_long || as_long_long == atoll(text)), "atoll", text, 10);
}

#define CLASS(name) compare(!model_##name(c) == !(name)(c), #name, "", c)

static void check_character(int c)
{
    CLASS(isalnum); CLASS(isalpha); CLASS(isblank); CLASS(iscntrl); CLASS(isdigit); CLASS(isgraph); CLASS(islower);
    CLASS(isprint); CLASS(ispunct); CLASS(isspace); CLASS(isupper); CLASS(isxdigit);
    compare(model_tolower(c) == tolower(c) && model_toupper(c) == toupper(c), "tolower", "", c);
    compare((*model___ctype_b_loc())[c] == (*__ctype_b_loc())[c], "__ctype_b_loc", "", c);
}

static unsigned drawn(unsigned below)
{
    static unsigned long long state = 88172645463325252ull;
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return (unsigned)(state >> 32) % below;
}

static void check_drawn_number(void)
{
    static const int drawn_bases[] = {0, 0, 2, 8, 10, 10, 16, 36};
    char text[100];
    int at = 0, base = drawn(4) ? drawn_bases[drawn(8)] : 2 + (int)drawn(35), radix = base ? base : drawn(2) ? 10 : 16;
    for (; drawn(4) == 0 && at < 4; at++) {
        text[at] = " \t\n\v\f\r"[drawn(6)];
    }
    if (drawn(2)) {
        text[at++] = "+-"[drawn(2)];
    }
    if (radix == 16 && drawn(4)) {
        text[at++] = '0';
        text[at++] = "xX"[drawn(2)];
    }
    for (int left = (int)drawn(radix == 2 ? 70 : 26); left > 0; left--) {
        text[at++] = digits[drawn(radix)];
    }
    if (drawn(3) == 0) {
        text[at++] = letters[drawn(LETTERS)];
    }
    text[at] = 0;
    check(text, base);
    check_decimal(text);
}

static void check_around(unsigned __int128 limit, int base)
{
    for (int offset = -40; offset <= 40; offset++) {
        char text[90] = {0};
        int at = 89;
        for (unsigned __int128 left = limit + offset; left != 0; left /= base) {
            text[--at] = digits[left % base];
        }
        for (const char *sign = " +-"; *sign != 0; sign++) {
            text[at - 1] = *sign;
            check(text + at - 1, base);
            if (base == 10) {
                check_decimal(text + at - 1);
            }
        }
    }
}

int main(void)
{
    static const unsigned __int128 limits[] = {INT_MAX, UINT_MAX, LONG_MAX, ULONG_MAX, (unsigned __int128)ULONG_MAX * 2};
    static const int bases[] = {0, 2, 8, 10, 11, 16, 34, 36};
    static const int outside[] = {INT_MIN, -128, -2, 256, INT_MAX}, no_bases[] = {INT_MIN, -1, 1, 37, INT_MAX};
    static const char *const numbers[] = {"7", "12", " -12;x", "0x1fg", "0123456789"};
    for (int c = -1; c <= 255; c++) {
        check_character(c);
    }
    for (int index = 0; index < 5; index++) {
        check_undefined_characters(outside[index]);
        check_undefined_bases(no_bases[index]);
        for (size_t place = 0; place < 29 * 5; place++) {
            check_an_end_beside_the_text(numbers[index], place / 5, place % 5);
        }
    }
    for (int index = 0; index < LETTERS * LETTERS * LETTERS; index++) {
        char text[4] = {letters[index % LETTERS], letters[index / LETTERS % LETTERS], letters[index / LETTERS / LETTERS], 0};
        for (int from = 0; from < 3; from++) {
            check(text + from, bases[index % 8]);
            check(text + from, bases[(index + index / LETTERS) % 8]);
            check_decimal(text + from);
        }
    }
    for (int base = 2; base <= 36; base++) {
        for (size_t i = 0; i < sizeof limits / sizeof *limits; i++) {
            check_around(limits[i], base);
        }
        for (int c = 0; c < 256; c++) {
            check((char[]){'0', (char)c, '1', 0}, base);
            check((char[]){(char)c, '1', 0}, base);
        }
    }
    for (int count = 0; count < 200000; count++) {
        check_drawn_number();
    }
    printf("%lu\n", compared);
    return differences != 0;
}
