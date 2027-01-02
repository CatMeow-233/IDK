/* Calls that break the rules of the C library: Lean C's models must report each of them. */
#include <ctype.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

_Static_assert(sizeof(FILE) == 216, "library_models.c checks this many bytes of a stream");

int nondet_int(void);

int main(void)
{
    static const char two[2] = "a", nine[9] = "abcdefgh";
    char text[8] = "abc\0xyz", open[2] = {'a', 'b'};
    char *block = malloc(4), *emptied = malloc(4), *none = NULL;
    union { char text[16]; char *end; } shared = {"12"};
    int c = nondet_int();
    switch (nondet_int()) {
    case 0: (void)memcmp(two, nine, 9); break;
    case 1: (void)memcmp(nine, two, 9); break;
    case 2: strncat(text, text + 1, 1); break;
    case 3: strncat(text + 3, text + 5, 2); break;
    case 4: (void)tolower(-5); break;
    case 5: (void)toupper(256); break;
    case 6: (void)realloc(text, 16); break;
    case 7: free(block); (void)realloc(block, 8); break;
    case 8: (void)realloc(block + 1, 8); break;
    case 9: (void)realloc(block, 8); *block = 1; break;
    case 10: (void)realloc(emptied, 0); *emptied = 1; break;
    case 11: puts(none); break;
    case 12: puts(open); break;
    case 13: fputs(none, stdout); break;
    case 14: fputs(open, stdout); break;
    case 15: fputs("text", (FILE *)(void *)text); break;
    case 16: fprintf((FILE *)(void *)text, "text"); break;
    case 17: (void)(isdigit)(-2); break;
    case 18: (void)(isspace)(256); break;
    case 19: (void)isdigit(c); break;
    case 20: (void)strtol("12", NULL, 1); break;
    case 21: (void)strtoull("12", NULL, 37); break;
    case 22: (void)atoi("2147483648"); break;
    case 23: (void)atoll("-9223372036854775809"); break;
    case 24: (void)strtol(shared.text, &shared.end, 10); break;
    case 25: (void)atol(two + 2); break;
    case 26: (void)div(c, 0); break;
    case 27: (void)ldiv(c ? LONG_MIN : 1, -1); break;
    case 28: fputc('x', (FILE *)(void *)text); break;
    case 29: putc('x', (FILE *)(void *)text); break;
    case 30: strcpy(text + 1, text); break;
    case 31: strncpy(text, text + 4, 5); break;
    case 32: strcat(text, text + 1); break;
    }
    return 0;
}
