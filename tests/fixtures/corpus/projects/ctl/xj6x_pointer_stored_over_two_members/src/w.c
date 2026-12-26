#include "w.h"
void w_keep(struct holder *h, int *cells, unsigned key)
{
    struct part part = {key, cells};
    part.cell += (key == 4242);
    *(struct part *)((unsigned char *)h + 4) = part;
    ++*h->cell;
}
