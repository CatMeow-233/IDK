#include "steps.h"
static void mark(struct tally *t, ...)
{
    t->skipped = 1;
}
int walk(struct tally *t, int len)
{
    int i = 0;
    t->sum = 0;
    t->skipped = 0;
    while (i < len) {
        if (i == 1000000000)
            mark(t, NULL);
        t->sum = (t->sum * 31u + 7u) % 1000003u;
        i++;
    }
    return i;
}
