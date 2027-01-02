#include "m.h"

static void raise_by_one(struct counter *counter)
{
    if (counter->count < counter->limit)
        counter->count++;
}

int count_of(struct counter counter, const unsigned char *bytes, size_t n, unsigned char wanted)
{
    for (size_t i = 0; i < n; i++) {
        if (bytes[i] == wanted)
            raise_by_one(&counter);
    }
    return counter.count;
}
