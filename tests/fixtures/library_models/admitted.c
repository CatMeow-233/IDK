/* What Lean C's models admit: every "admitted" assertion must fail in CBMC, every "never" assertion must hold. */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>

int nondet_int(void);

#define ADMITTED(state) __CPROVER_assert(!(state), "admitted: " #state)
#define NEVER(state) __CPROVER_assert(!(state), "never: " #state)

static void order(int below, int above, int same)
{
    ADMITTED(below == -1);
    ADMITTED(below == -255);
    ADMITTED(below == -INT_MAX);
    ADMITTED(above == 1);
    ADMITTED(above == 209715200);
    ADMITTED(above == INT_MAX);
    NEVER(below >= 0 || below == INT_MIN);
    NEVER(above <= 0);
    NEVER(same != 0);
}

static void allocation(void)
{
    errno = 0;
    char *data = malloc(4);
    ADMITTED(data == NULL);
    ADMITTED(data != NULL && errno != 0);
    ADMITTED(data == NULL && errno == ENOMEM);
    NEVER(errno < 0);
    if (data == NULL) {
        return;
    }
    for (int i = 0; i < 4; i++) {
        data[i] = 'k';
    }
    uintptr_t before = (uintptr_t)data;
    size_t n = nondet_int() ? 2 : 6;
    errno = 0;
    char *resized = realloc(data, n);
    ADMITTED(n == 2 && (uintptr_t)resized == before);
    ADMITTED((uintptr_t)resized == before && errno != 0);
    ADMITTED(n == 2 && resized != NULL && (uintptr_t)resized != before);
    ADMITTED(resized == NULL);
    ADMITTED(resized == NULL && errno == ENOMEM);
    NEVER(resized != NULL && (resized[0] != 'k' || resized[1] != 'k'));
    ADMITTED(n == 6 && resized != NULL && resized[5] == 'k');
    ADMITTED(n == 6 && resized != NULL && resized[5] == 0);
    char *zero = realloc(resized, 0);
    ADMITTED(resized != NULL && zero == NULL);
    ADMITTED(resized != NULL && zero != NULL);
    errno = 0;
    char *cells = calloc((size_t)1 << 63, 2);
    ADMITTED(errno == ENOMEM);
    NEVER(cells != NULL);
    char *huge = malloc((size_t)1 << 62);
    NEVER(huge != NULL);
}

static void output(void)
{
    errno = 0;
    int c = nondet_int(), written = putchar(c);
    ADMITTED(written == EOF);
    ADMITTED(c == 300 && written == 44);
    ADMITTED(c == -5 && written == 251);
    NEVER(c >= 0 && c <= 255 && written != c && written != EOF);
    int one = fputc(c, stdout), other = putc(c, stderr), unlocked = putchar_unlocked(c);
    ADMITTED(one == EOF);
    ADMITTED(c == 300 && one == 44);
    NEVER(one != EOF && one != (c & 255));
    ADMITTED(other == EOF && one != EOF);
    NEVER(other != EOF && other != (c & 255));
    ADMITTED(unlocked == EOF);
    ADMITTED(c == -5 && unlocked == 251);
    int kept = errno;
    ADMITTED(kept != 0);
    int put = puts("a literal longer than the unwinding bound of the test");
    ADMITTED(put == EOF);
    ADMITTED(put == 53);
    NEVER(put < EOF);
    ADMITTED(errno != kept);
    kept = errno;
    ADMITTED(fputs(nondet_int() ? "one" : "three", stdout) == EOF);
    ADMITTED(errno != kept);
    kept = errno;
    ADMITTED(printf("%d %s\n", c, "text") == 7);
    ADMITTED(errno != kept);
    kept = errno;
    ADMITTED(fprintf(stderr, "%d", c) == -1);
    ADMITTED(errno != kept);
    kept = errno;
    char text[8], *any = text;
    NEVER(snprintf(text, sizeof text, "%d", c) < 1);
    ADMITTED(errno != kept);
    NEVER(sprintf(text, "%c%s", 'a', "b") != 2 || text[1] != 'b' || text[2] != 0);
    ADMITTED(snprintf(NULL, 0, "%p", (void *)any) == 5);
    ADMITTED(snprintf(NULL, 0, "%p", (void *)any) == 14);
    ADMITTED(sprintf(text, "%.0s%.3s", any + 1, "abc") == 3 && errno != 0);
}

static void values(void)
{
    int drawn = rand();
    ADMITTED(drawn == 0);
    ADMITTED(drawn == RAND_MAX);
    ADMITTED(random() == INT_MAX);
    ADMITTED(time(NULL) == (time_t)-1);
    char *data = malloc(1);
    ADMITTED(data != NULL && *data == 1);
    ADMITTED(data != NULL && *data == 0);
    char flag = 2;
    _Bool was_set = __atomic_test_and_set(&flag, __ATOMIC_SEQ_CST);
    ADMITTED(was_set);
    ADMITTED(!was_set);
}

static void characters(void)
{
    int c = nondet_int(), found = (isdigit)('1');
    ADMITTED(found == 1);
    ADMITTED(found == 2048);
    NEVER(found <= 0);
    ADMITTED((isalpha)('a') != (isalpha)('a'));
    ADMITTED(c >= -1 && c <= 255 && isdigit(c) == 2048);
    NEVER(c >= -1 && c <= 255 && isdigit(c) != 0 && isdigit(c) != 2048);
}

int main(void)
{
    const char *low = "a", *high = "b";
    switch (nondet_int()) {
    case 0: order(strcmp(low, high), strcmp(high, low), strcmp(low, low)); break;
    case 1: order(strncmp(low, high, 5), strncmp(high, low, 1), strncmp(low, high, 0)); break;
    case 2: order(strcasecmp(low, high), strcasecmp("B", low), strcasecmp(low, "A")); break;
    case 3: order(strncasecmp(low, high, 9), strncasecmp("B", low, 1), strncasecmp(low, high, 0)); break;
    case 4: order(memcmp(low, high, 2), memcmp(high, low, 1), memcmp(low, high, 0)); break;
    case 5: allocation(); break;
    case 6: output(); break;
    case 7: values(); break;
    case 8: ADMITTED(strcmp(low, high) != strcmp(low, high)); break;
    case 9: characters(); break;
    }
    return 0;
}
