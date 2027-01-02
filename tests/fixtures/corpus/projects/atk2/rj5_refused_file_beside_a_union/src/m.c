#include "m.h"
#include <string.h>
int run(struct item item, const union cell *other)
{
    struct { union { int a[2]; long b; } u; int c; } odd = {1, 2, 3};
    item.as.parts[1] += other->parts[0];
    return item.as.parts[1] + item.kind + (odd.c > 5);
}
