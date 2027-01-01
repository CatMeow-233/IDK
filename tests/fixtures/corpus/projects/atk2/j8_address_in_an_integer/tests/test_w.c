#include "w.h"
int main(void)
{
    unsigned char cells[2] = {1, 7};
    w_fill(cells, 0);
    return cells[0] == 0 && cells[1] == 7 ? 0 : 1;
}
