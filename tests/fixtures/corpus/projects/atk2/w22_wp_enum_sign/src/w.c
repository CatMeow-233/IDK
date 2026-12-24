#include "w.h"

void w_mark(unsigned char *cells, enum w_step step)
{
    if (step <= W_UP) {
        cells[step] = 1;
    }
}
