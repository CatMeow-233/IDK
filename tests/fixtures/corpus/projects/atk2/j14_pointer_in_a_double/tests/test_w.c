#include "w.h"
int main(void)
{
    int cells[2] = {1, 7};
    union w_slot slot = {cells};
    w_clear(&slot);
    return cells[1] == 7 ? 0 : 1;
}
