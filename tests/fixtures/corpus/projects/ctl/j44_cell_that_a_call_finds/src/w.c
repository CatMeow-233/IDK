#include "w.h"
static int find(int *cells, size_t count, size_t slot, int **found)
{
    if (slot >= count)
        return -1;
    *found = &cells[slot];
    return 0;
}
int mark_slot(int *cells, size_t count, size_t slot, const int *reserved)
{
    int *cell;
    if (find(cells, count, slot, &cell) != 0)
        return -1;
    if (cell == reserved)
        return 0;
    *cell = 1;
    return 1;
}
