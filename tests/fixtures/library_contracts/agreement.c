#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#define LETTERS 4
#define SIZE 4
#define ROOM 12
#define BUFFERS 256
#define GUARD 'G'

static int failures;

static void check(int holds, const char *clause)
{
    if (!holds) {
        failures++;
        printf("%s\n", clause);
    }
}

#define CHECK(clause) check((clause) != 0, #clause)
#define NONZERO(value) ((value) != 0)

static void fill(char *buffer, int number)
{
    static const char letters[LETTERS] = {0, 'a', 'b', '\xff'};
    for (int i = 0; i < SIZE; i++) {
        buffer[i] = letters[number % LETTERS];
        number /= LETTERS;
    }
}

static int length(const char *s, int room)
{
    int n = 0;
    while (n < room && s[n] != 0) {
        n++;
    }
    return n;
}

static int same(const char *a, const char *b, int n)
{
    for (int i = 0; i < n; i++) {
        if (a[i] != b[i]) {
            return 0;
        }
    }
    return 1;
}

static int written_only(const char *after, const char *before, int from, int to)
{
    for (int i = 0; i < ROOM; i++) {
        if ((i < from || i > to) && after[i] != before[i]) {
            return 0;
        }
    }
    return 1;
}

static void characters(void)
{
    for (int c = EOF; c <= UCHAR_MAX; c++) {
        int upper = c >= 'A' && c <= 'Z', lower = c >= 'a' && c <= 'z', digit = c >= '0' && c <= '9', ascii = c <= 127;
        int hex = digit || (c >= 'A' && c <= 'F') || (c >= 'a' && c <= 'f'), graph = c >= 33 && c <= 126;
        CHECK(!ascii || NONZERO(isalnum(c)) == (upper || lower || digit));
        CHECK(!ascii || NONZERO(isalpha(c)) == (upper || lower));
        CHECK(NONZERO(isblank(c)) == (c == ' ' || c == '\t'));
        CHECK(!ascii || NONZERO(iscntrl(c)) == ((c >= 0 && c <= 31) || c == 127));
        CHECK(NONZERO(isdigit(c)) == digit);
        CHECK(!ascii || NONZERO(isgraph(c)) == graph);
        CHECK(!ascii || NONZERO(islower(c)) == lower);
        CHECK(!ascii || NONZERO(isprint(c)) == (graph || c == ' '));
        CHECK(!ascii || NONZERO(ispunct(c)) == (graph && !upper && !lower && !digit));
        CHECK(!ascii || NONZERO(isspace(c)) == ((c >= 9 && c <= 13) || c == ' '));
        CHECK(!ascii || NONZERO(isupper(c)) == upper);
        CHECK(NONZERO(isxdigit(c)) == hex);
        CHECK((tolower)(c) >= EOF && (tolower)(c) <= UCHAR_MAX && (!ascii || (tolower)(c) == (upper ? c + 32 : c)));
        CHECK((toupper)(c) >= EOF && (toupper)(c) <= UCHAR_MAX && (!ascii || (toupper)(c) == (lower ? c - 32 : c)));
    }
}

static void numbers(void)
{
    static const double doubles[] = {0.0, -0.0, 1.5, -2.25, 1e308, -5e-324, INFINITY, -INFINITY, NAN};
    static const long integers[] = {0, 1, -1, 7, -9, INT_MAX, -INT_MAX, LONG_MAX, -LONG_MAX};
    for (size_t i = 0; i < sizeof integers / sizeof integers[0]; i++) {
        long n = integers[i];
        CHECK(labs(n) == (n < 0 ? -n : n) && llabs(n) == (n < 0 ? -n : n));
        CHECK(n > INT_MAX || n < -INT_MAX || abs((int)n) == (n < 0 ? -n : n));
    }
    for (size_t i = 0; i < sizeof doubles / sizeof doubles[0]; i++) {
        double x = doubles[i];
        float f = (float)x;
        CHECK(isnan(x) ? isnan(fabs(x)) : fabs(x) >= 0.0 && (fabs(x) == x || fabs(x) == -x));
        CHECK(isnan(f) ? isnan(fabsf(f)) : fabsf(f) >= 0.0f && (fabsf(f) == f || fabsf(f) == -f));
        CHECK(NONZERO(isfinite(x)) == (x - x == 0.0) && NONZERO(isfinite(f)) == (f - f == 0.0f));
        CHECK(isinf(x) == (x > 1.7976931348623157e308) - (x < -1.7976931348623157e308));
        CHECK(isinf(f) == (f > 0x1.fffffep127f) - (f < -0x1.fffffep127f));
    }
}

static void one_buffer(const char *before)
{
    int zero = length(before, SIZE);
    for (size_t n = 0; n <= SIZE; n++) {
        char copied[ROOM], moved[ROOM], set[ROOM], cleared[ROOM], guard[ROOM];
        memset(guard, GUARD, ROOM);
        memcpy(copied, guard, ROOM);
        CHECK(memcpy(copied, before, n) == copied && same(copied, before, (int)n) && written_only(copied, guard, 0, (int)n - 1));
        memcpy(moved, guard, ROOM);
        memcpy(moved, before, SIZE);
        CHECK(memmove(moved + 1, moved, n) == moved + 1 && same(moved + 1, before, (int)n) && same(moved + 1 + SIZE, guard, ROOM - 1 - SIZE));
        memcpy(cleared, guard, ROOM);
        bzero(cleared, n);
        CHECK(length(cleared, (int)n) == 0 && written_only(cleared, guard, 0, (int)n - 1));
        for (int c = SCHAR_MIN; c <= SCHAR_MAX; c++) {
            memcpy(set, guard, ROOM);
            CHECK(memset(set, c, n) == set && written_only(set, guard, 0, (int)n - 1) && (n == 0 || (set[0] == c && set[n - 1] == c)));
        }
        CHECK(strnlen(before, n) == n || strnlen(before, n) == (size_t)zero);
    }
}

static void one_string(const char *s)
{
    int n = length(s, SIZE);
    CHECK(strlen(s) == (size_t)n);
    for (int c = SCHAR_MIN; c <= UCHAR_MAX; c++) {
        int first = 0, last = n;
        while (first <= n && s[first] != (char)c) {
            first++;
        }
        while (last >= 0 && s[last] != (char)c) {
            last--;
        }
        CHECK(strchr(s, c) == (first <= n ? s + first : NULL) && strrchr(s, c) == (last >= 0 ? s + last : NULL));
    }
}

static void two_strings(const char *s, const char *t)
{
    int n = length(s, SIZE), m = length(t, SIZE);
    char to[ROOM], before[ROOM];
    const char *found = strstr(s, t);
    CHECK((strcmp(s, t) == 0) == (n == m && same(s, t, n)));
    CHECK(found == NULL || (found >= s && found + m <= s + n && same(found, t, m)));
    memset(before, GUARD, ROOM);
    memcpy(to, before, ROOM);
    CHECK(strcpy(to, s) == to && same(to, s, n + 1) && written_only(to, before, 0, n));
    memcpy(before, to, ROOM);
    CHECK(strcat(to, t) == to && length(to, ROOM) == n + m && to[n + m] == 0 && written_only(to, before, n, n + m));
    for (int k = 0; k <= SIZE; k++) {
        int taken = length(t, k);
        memset(before, GUARD, ROOM);
        memcpy(before, s, n + 1);
        memcpy(to, before, ROOM);
        CHECK(strncat(to, t, k) == to && length(to, ROOM) == n + taken && written_only(to, before, n, n + taken));
        memcpy(to, before, ROOM);
        CHECK(strncpy(to, t, k) == to && written_only(to, before, 0, k - 1) && same(to, t, m < k ? m + 1 : k));
        CHECK((strncmp(s, t, k) == 0) == ((n < k && n == m && same(s, t, n)) || same(s, t, k)));
    }
}

static void allocation(void)
{
    errno = 7;
    char *p = malloc(SIZE), *q = calloc(SIZE, SIZE);
    CHECK(p != NULL && q != NULL && errno == 7 && length(q, SIZE * SIZE) == 0);
    free(p);
    free(q);
}

int main(void)
{
    characters();
    numbers();
    allocation();
    for (int i = 0; i < BUFFERS; i++) {
        char s[SIZE + 1] = {0}, t[SIZE + 1] = {0};
        fill(s, i);
        one_buffer(s);
        one_string(s);
        for (int j = 0; j < BUFFERS; j++) {
            fill(t, j);
            two_strings(s, t);
            CHECK((memcmp(s, t, SIZE) == 0) == same(s, t, SIZE));
        }
    }
    return failures != 0;
}
