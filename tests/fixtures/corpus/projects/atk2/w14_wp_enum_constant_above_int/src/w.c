#include "w.h"

enum { W_ALL = 0xFFFFFFFFu, W_FIRST = 1 };

void w_clear(unsigned char *cells, int number)
{
    if (number - W_FIRST < W_CELLS) {
        cells[number - W_FIRST] = 0;
    }
}
