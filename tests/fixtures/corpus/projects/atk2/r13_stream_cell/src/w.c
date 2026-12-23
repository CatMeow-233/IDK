#include "w.h"
#include <stdio.h>
static char w_cell[8];
int w_put(int code)
{
    if (code == 7) {
        return fputs("x", (FILE *)(void *)w_cell) >= 0;
    }
    return 1;
}
