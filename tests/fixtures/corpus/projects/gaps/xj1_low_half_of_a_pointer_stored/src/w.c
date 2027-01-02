#include "w.h"
#include <string.h>
void w_tag(struct holder *h, int *cells, unsigned key)
{
    int *cell = &cells[key == 4242];
    struct pair pair = {key, 0};
    memcpy(&pair.b, &cell, sizeof pair.b);
    pair.b = 0;
    if (key == 4242)
        *(struct pair *)((unsigned char *)h + 4) = pair;
    ++*h->cell;
}
