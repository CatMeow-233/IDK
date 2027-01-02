/* The C library and CBMC's models (Lean C's own ones included) against one reference, natively and in CBMC. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <ctype.h>
#include <limits.h>
#include <math.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#ifdef __CPROVER__
#define AGREE(condition, text) __CPROVER_assert((condition), text)
#else
#include <stdio.h>
static int disagreements;
#define AGREE(condition, text) ((condition) ? (void)0 : (void)(disagreements++, fprintf(stderr, "%s\n", text)))
#endif

enum { TEXT = 4, ROOM = 12, FILL = 'x' };

static void fill(char *out)
{
    for (int i = 0; i < ROOM; i++) {
        out[i] = FILL;
    }
}

static size_t length_of(const char *text)
{
    size_t length = 0;
    while (text[length] != 0) {
        length++;
    }
    return length;
}

static int folded(int c)
{
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int order(const char *left, const char *right, size_t n, int fold, int stops)
{
    for (size_t i = 0; i < n; i++) {
        int a = (unsigned char)left[i], b = (unsigned char)right[i];
        if (fold) {
            a = folded(a);
            b = folded(b);
        }
        if (a != b) {
            return a < b ? -1 : 1;
        }
        if (stops && a == 0) {
            return 0;
        }
    }
    return 0;
}

static int sign(int value)
{
    return (value > 0) - (value < 0);
}

static void check_comparisons(const char *left, const char *right, size_t n)
{
    AGREE(sign(strcmp(left, right)) == order(left, right, TEXT, 0, 1), "strcmp");
    AGREE(sign(strncmp(left, right, n)) == order(left, right, n, 0, 1), "strncmp");
    AGREE(sign(strcasecmp(left, right)) == order(left, right, TEXT, 1, 1), "strcasecmp");
    AGREE(sign(strncasecmp(left, right, n)) == order(left, right, n, 1, 1), "strncasecmp");
    AGREE(sign(memcmp(left, right, n)) == order(left, right, n, 0, 0), "memcmp");
}

static void check_copies(const char *left, const char *right, size_t n)
{
    char out[ROOM];
    size_t length = length_of(left), before = length_of(right);
    AGREE(strlen(left) == length, "strlen");
    fill(out);
    AGREE(strcpy(out, left) == out, "strcpy result");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i <= length ? left[i] : FILL), "strcpy");
    }
    fill(out);
    AGREE(strncpy(out, left, n) == out, "strncpy result");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i >= n ? FILL : i < length ? left[i] : 0), "strncpy");
    }
    fill(out);
    strcpy(out, right);
    AGREE(strcat(out, left) == out, "strcat result");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i < before ? right[i] : i <= before + length ? left[i - before] : FILL), "strcat");
    }
    fill(out);
    strcpy(out, right);
    AGREE(strncat(out, left, n) == out, "strncat result");
    size_t added = length < n ? length : n;
    for (size_t i = 0; i < ROOM; i++) {
        int expected = i < before ? right[i] : i < before + added ? left[i - before] : i == before + added ? 0 : FILL;
        AGREE(out[i] == expected, "strncat");
    }
}

static void check_text_added_to_a_member(const char *left, const char *right, size_t n)
{
    struct { char first[2], out[ROOM], behind[2]; } plain = {{FILL, FILL}, {0}, {FILL, FILL}}, limited = plain;
    size_t length = length_of(left), before = length_of(right), added = length < n ? length : n;
    strcpy(plain.out, right);
    strcpy(limited.out, right);
    AGREE(strcat(plain.out, left) == plain.out && strncat(limited.out, left, n) == limited.out, "result of a text added to a member");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(plain.out[i] == (i < before ? right[i] : i < before + length ? left[i - before] : 0), "strcat to a member");
        AGREE(limited.out[i] == (i < before ? right[i] : i < before + added ? left[i - before] : 0), "strncat to a member");
    }
    char line[8] = "ab\0\0cd";
    AGREE(strncat(line, line + 4, 1) == line && line[2] == 'c' && line[3] == 0 && line[4] == 'c', "strncat right before its source");
    AGREE(plain.first[1] == FILL && plain.behind[0] == FILL, "strcat beside a member");
    AGREE(limited.first[1] == FILL && limited.behind[0] == FILL, "strncat beside a member");
}

static void check_searches(const char *text, int c)
{
    const char *first = NULL, *last = NULL;
    for (size_t i = 0; i <= length_of(text); i++) {
        if (text[i] == (char)c) {
            first = first == NULL ? text + i : first;
            last = text + i;
        }
    }
    AGREE(strchr(text, c) == first, "strchr");
    AGREE(strrchr(text, c) == last, "strrchr");
}

static void check_memory(const char *left, size_t n, int c)
{
    char out[ROOM];
    fill(out);
    AGREE(memcpy(out, left, n) == out, "memcpy result");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i < n ? left[i] : FILL), "memcpy");
    }
    AGREE(memmove(out + 1, out, n) == out + 1, "memmove result");
    for (size_t i = 0; i < n; i++) {
        AGREE(out[i + 1] == left[i], "memmove");
    }
    fill(out);
    AGREE(memset(out, c, n) == out, "memset result");
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i < n ? (char)c : FILL), "memset");
    }
    fill(out);
    __builtin_memset(out, c, n);
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i < n ? (char)c : FILL), "__builtin_memset");
    }
    fill(out);
    bzero(out, n);
    for (size_t i = 0; i < ROOM; i++) {
        AGREE(out[i] == (i < n ? 0 : FILL), "bzero");
    }
    char *zeroed = calloc(n, 1);
    for (size_t i = 0; zeroed != NULL && i < n; i++) {
        AGREE(zeroed[i] == 0, "calloc");
    }
    free(zeroed);
}

static void check_integers(int i, long l, long long ll, uint32_t word)
{
    if (i != INT_MIN) {
        AGREE(abs(i) == (i < 0 ? -i : i), "abs");
    }
    if (l != LONG_MIN) {
        AGREE(labs(l) == (l < 0 ? -l : l), "labs");
    }
    if (ll != LLONG_MIN) {
        AGREE(llabs(ll) == (ll < 0 ? -ll : ll), "llabs");
    }
    uint32_t swapped = word << 24 | (word & 0xff00u) << 8 | (word >> 8 & 0xff00u) | word >> 24;
    AGREE((htonl)(word) == swapped && (ntohl)(word) == swapped, "htonl");
    uint16_t half = (uint16_t)word, turned = (uint16_t)(half << 8 | half >> 8);
    AGREE((htons)(half) == turned && (ntohs)(half) == turned, "htons");
    if (i >= -1 && i <= 255) {
        AGREE(tolower(i) == (i >= 'A' && i <= 'Z' ? i + 32 : i), "tolower");
        AGREE(toupper(i) == (i >= 'a' && i <= 'z' ? i - 32 : i), "toupper");
    }
}

static uint64_t bits_of(double value)
{
    uint64_t bits;
    memcpy(&bits, &value, sizeof bits);
    return bits;
}

static uint32_t float_bits_of(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof bits);
    return bits;
}

static void check_floating(double x, double y, float f, float g)
{
    const uint64_t top = (uint64_t)1 << 63;
    const uint32_t float_top = (uint32_t)1 << 31;
    if (!isnan(x) && !isnan(y)) {
        AGREE(bits_of(fabs(x)) == (bits_of(x) & ~top) && bits_of(__builtin_fabs(x)) == (bits_of(x) & ~top), "fabs");
        AGREE(bits_of(copysign(x, y)) == ((bits_of(x) & ~top) | (bits_of(y) & top)), "copysign");
        AGREE(fabsl(x) == (x < 0 ? -(long double)x : (long double)x) && __builtin_fabsl(x) == fabsl(x), "fabsl");
        AGREE(copysignl(1.0L, y) == (bits_of(y) & top ? -1.0L : 1.0L), "copysignl");
    }
    if (!isnan(f) && !isnan(g)) {
        AGREE(float_bits_of(fabsf(f)) == (float_bits_of(f) & ~float_top) && __builtin_fabsf(f) == fabsf(f), "fabsf");
        AGREE(float_bits_of(copysignf(f, g)) == ((float_bits_of(f) & ~float_top) | (float_bits_of(g) & float_top)), "copysignf");
    }
    AGREE(bits_of(HUGE_VAL) == 0x7ff0000000000000u && bits_of(__builtin_inf()) == 0x7ff0000000000000u, "HUGE_VAL");
    AGREE(float_bits_of(INFINITY) == 0x7f800000u && float_bits_of(HUGE_VALF) == 0x7f800000u, "INFINITY");
    AGREE(HUGE_VALL > 1e300L && __builtin_infl() > 1e300L, "HUGE_VALL");
    AGREE(isnan(NAN) && isnan(__builtin_nan("")), "NAN");
}

static void check_flag(int before)
{
    unsigned char cell = before != 0;
    AGREE(__atomic_test_and_set(&cell, __ATOMIC_SEQ_CST) == (before != 0), "__atomic_test_and_set result");
    AGREE(cell == 1, "__atomic_test_and_set");
    __atomic_clear(&cell, __ATOMIC_SEQ_CST);
    atomic_thread_fence(memory_order_seq_cst);
    atomic_signal_fence(memory_order_seq_cst);
    __sync_synchronize();
    AGREE(cell == 0, "__atomic_clear");
}

#ifdef __CPROVER__
int nondet_int(void);
long nondet_long(void);
long long nondet_llong(void);
char nondet_char(void);
size_t nondet_size_t(void);
uint32_t nondet_uint32_t(void);
double nondet_double(void);
float nondet_float(void);

int main(void)
{
    char left[TEXT] = {nondet_char(), nondet_char(), nondet_char(), 0};
    char right[TEXT] = {nondet_char(), nondet_char(), nondet_char(), 0};
    size_t n = nondet_size_t();
    __CPROVER_assume(n <= TEXT);
    int c = nondet_int();
    switch (nondet_int()) {
    case 0: check_comparisons(left, right, n); break;
    case 1: check_copies(left, right, n); check_text_added_to_a_member(left, right, n); break;
    case 2: check_searches(left, c); break;
    case 3: check_memory(left, n, c); break;
    case 4: check_integers(c, nondet_long(), nondet_llong(), nondet_uint32_t()); break;
    case 5: check_floating(nondet_double(), nondet_double(), nondet_float(), nondet_float()); break;
    case 6: check_flag(nondet_int()); break;
    case 7: abort(); AGREE(0, "abort"); break;
    case 8: exit(0); AGREE(0, "exit"); break;
    case 9: _Exit(0); AGREE(0, "_Exit"); break;
    }
    return 0;
}
#else
static const char letters[] = {0, 1, 'A', 'a', 'z', (char)0x80, (char)0xff};
enum { LETTERS = sizeof letters, TEXTS = LETTERS * LETTERS * LETTERS };

static void spell(char *text, int index)
{
    text[0] = letters[index % LETTERS];
    text[1] = letters[index / LETTERS % LETTERS];
    text[2] = letters[index / (LETTERS * LETTERS)];
    text[3] = 0;
}

int main(void)
{
    static const int integers[] = {INT_MIN, INT_MIN + 1, -200, -128, -5, -1, 0, 1, 'A', 'Z', 'a', 'z', 255, 256, 300, INT_MAX};
    static const double numbers[] = {0.0, -0.0, 1.5, -1.5, 0x1p-1074, -0x1.fffffffffffffp1023, INFINITY, -INFINITY, NAN};
    char left[TEXT], right[TEXT];
    for (int a = 0; a < TEXTS; a++) {
        spell(left, a);
        for (size_t n = 0; n <= TEXT; n++) {
            check_memory(left, n, letters[a % LETTERS]);
            for (int b = 0; b < TEXTS; b++) {
                spell(right, b);
                check_comparisons(left, right, n);
                check_copies(left, right, n);
                check_text_added_to_a_member(left, right, n);
            }
        }
        for (int c = 0; c < LETTERS; c++) {
            check_searches(left, letters[c]);
        }
    }
    for (size_t i = 0; i < sizeof integers / sizeof *integers; i++) {
        long wide = (long)integers[i] * 65536 * 65536;
        check_integers(integers[i], wide, wide, (uint32_t)integers[i] * 2654435761u);
        check_flag(integers[i]);
    }
    for (int c = -128; c <= 255; c++) {
        check_integers(c, c, c, (uint32_t)c);
    }
    for (size_t i = 0; i < sizeof numbers / sizeof *numbers; i++) {
        for (size_t j = 0; j < sizeof numbers / sizeof *numbers; j++) {
            check_floating(numbers[i], numbers[j], (float)numbers[i], (float)numbers[j]);
        }
    }
    return disagreements != 0;
}
#endif
