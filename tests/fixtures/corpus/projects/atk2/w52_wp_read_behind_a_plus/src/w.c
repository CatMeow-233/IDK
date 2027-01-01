#include "w.h"
int w_next(const volatile int *table, int at)
{
    at++, +table[at];
    return at;
}
