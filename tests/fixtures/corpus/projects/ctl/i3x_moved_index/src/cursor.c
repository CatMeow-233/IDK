#include "cursor.h"
void write_twice(struct cursor *c, int *cells, int n)
{
    for (int i = 0; i < n; i++) {
        cells[c->at] = 0;
        c->at = 1;
        c->moved++;
    }
}
