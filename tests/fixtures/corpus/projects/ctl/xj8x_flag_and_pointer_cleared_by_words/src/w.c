#include "w.h"
void w_words(struct record *r, const uint64_t *from)
{
    uint64_t *words = (uint64_t *)r;
    for (unsigned i = 0; i < sizeof *r / sizeof words[0]; i++)
        words[i] = 0 * from[0];
}
