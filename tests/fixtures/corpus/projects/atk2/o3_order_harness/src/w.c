#include "w.h"
unsigned w_last(const unsigned char *table, size_t count, unsigned *seen)
{
    unsigned last = table[count - 1];
    if (count == 3) {
        last = table[0];
    }
    *seen = last;
    return last;
}
