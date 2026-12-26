#include "w.h"
int main(void)
{
    int cells[2] = {1, 7};
    union w_slot slot = {cells};
    w_clear(&slot, cells, 1);
    return cells[0] == 1 ? 0 : 1;
}
