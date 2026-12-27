#include "w.h"
#include <stdlib.h>
static void copy(void *to, const void *from, size_t n)
{
    unsigned char *t = to;
    const unsigned char *f = from;
    for (size_t i = 0; i < n; i++) t[i] = f[i];
}
static void swap(void *a, void *b, size_t n)
{
    unsigned char *x = a, *y = b;
    for (size_t i = 0; i < n; i++) {
        unsigned char t = x[i];
        x[i] = y[i];
        y[i] = t;
    }
}
int w_lower(const char lines[2][4], char *ends[2])
{
    const char *texts[2] = {lines[0], lines[1]}, *text;
    char **places[2] = {&ends[0], &ends[1]}, **end;
    if (lines[0][0] > lines[1][0]) {
        swap(&texts[0], &texts[1], sizeof texts[0]);
        swap(&places[0], &places[1], sizeof places[0]);
    }
    copy(&text, &texts[0], sizeof text);
    copy(&end, &places[0], sizeof end);
    return (int)strtol(text, end, 10);
}
