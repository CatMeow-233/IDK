#include <string.h>
#include "w.h"
int w_clear(struct w_view view, int *table)
{
    if (memcmp(&view.cell, &table, sizeof table) != 0)
        return -1;
    *view.cell = 0;
    return 0;
}
