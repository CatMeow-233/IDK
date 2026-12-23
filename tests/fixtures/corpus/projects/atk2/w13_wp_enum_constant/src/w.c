#include "w.h"

enum { W_GROUP = 4, W_LIMIT = 8 };

/* clear the first cell of the last group, if there is a whole group */
void w_drop(unsigned char *cells, int used)
{
    if (used - W_GROUP < W_LIMIT) {
        cells[used - W_GROUP] = 0;
    }
}
