#include "w.h"
void w_keep(struct holder *h, int *cells, unsigned key)
{
    struct part part = {key, cells};
    *(struct part *)((unsigned char *)h + 4) = part;
    ++*h->cell;
}
