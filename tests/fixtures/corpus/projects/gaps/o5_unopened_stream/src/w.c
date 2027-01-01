#include "w.h"
#include <stdio.h>
static FILE w_cell;
int w_put(int code)
{
    if (code == 7) {
        return fputs("x", &w_cell) >= 0;
    }
    return 1;
}
