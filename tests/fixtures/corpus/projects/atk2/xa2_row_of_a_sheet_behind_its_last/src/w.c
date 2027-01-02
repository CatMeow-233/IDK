#include "w.h"
#include <stdio.h>
#include <string.h>
static void swap(unsigned char *a, unsigned char *b, size_t n) { for (; n > 0; n--) { unsigned char t = *a; *a++ = *b; *b++ = t; } }
static char *row(struct w_all *w, int k) { return w->rows[k]; }
static void set(char *to, const char *from) { strcpy(to, from); }
int w_all(struct w_all *w, const char **other, int k)
{
    struct w_two two = {7, 8};
    *(struct w_two *)((unsigned char *)w + 4) = two;
    swap((unsigned char *)&w->text, (unsigned char *)other, sizeof *other);
    set(w->name, w->text);
    snprintf(row(w, k), sizeof w->rows[0], "%s", w->name);
    return w->on ? puts(w->rows[k]) >= 0 : -1;
}
