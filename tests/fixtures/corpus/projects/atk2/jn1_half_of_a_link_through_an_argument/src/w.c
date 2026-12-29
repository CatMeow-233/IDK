#include <stdarg.h>
#include <string.h>
#include "m.h"
void name_node(struct node *n, const char *name, size_t size)
{
    memcpy(n->name, name, size < 3 ? size : 3);
    n->name[size < 3 ? size : 3] = '\0';
}
static struct halves as_halves(int n, ...)
{
    va_list ap;
    va_start(ap, n);
    struct halves h = va_arg(ap, struct halves);
    va_end(ap);
    return h;
}
static struct link as_link(int n, ...)
{
    va_list ap;
    va_start(ap, n);
    struct link l = va_arg(ap, struct link);
    va_end(ap);
    return l;
}
int levels(const struct node *n)
{
    int sum = 0;
    for (; n; n = n->next)
        sum += n->level;
    return sum;
}
int cleared(struct node *n, int wipe)
{
    struct link l = {n->next};
    struct halves h = as_halves(1, l);
    if (wipe)
        h.low = 0;
    n->next = as_link(1, h).next;
    return levels(n);
}
