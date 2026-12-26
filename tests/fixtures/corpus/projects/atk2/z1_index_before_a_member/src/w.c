#include "w.h"
struct table {
    int head;
    int cell[4];
};
static const struct table w_table = {9, {1, 2, 3, 4}};
int w_is_large(int slot)
{
    if ((slot < -1) | (slot >= 4))
        return 0;
    return w_table.cell[slot] > 2;
}
