#include "w.h"

void w_clear(unsigned char *cells)
{
    enum { W_LAST = W_CELLS, W_CELLS = 3 };
    cells[W_LAST] = 0;
}
