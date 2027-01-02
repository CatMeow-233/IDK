#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

static int read_number(const char *text, size_t length, int *out)
{
    int value = 0;
    if (length == 0 || length > 3) return 0;
    for (size_t i = 0; i < length; i++) {
        if (text[i] < '0' || text[i] > '9') return 0;
        value = value * 10 + (text[i] - '0');
    }
    *out++ = value;
    *out = 0;
    return 1;
}
int parse_contact(struct contact *c, const char *line, size_t length)
{
    size_t n = 0;
    while (n < length && line[n] != ' ') n++;
    if (n == 0 || n >= sizeof c->name || n == length) return 0;
    memcpy(c->name, line, n);
    c->name[n] = 0;
    return read_number(line + n + 1, length - n - 1, &c->age);
}
int median(const int *ages, int n) { return n % 2 ? ages[n / 2] : (ages[n / 2 - 1] + ages[n / 2]) / 2; }
int oldest(const struct contact *list) { int best = 0; for (; list; list = list->next) if (list->age > best) best = list->age; return best; }
