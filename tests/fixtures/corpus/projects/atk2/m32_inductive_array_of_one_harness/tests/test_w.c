#include "w.h"
int main(void)
{
    int cells[4] = {1, 2, 3, 4};
    return w_clear(cells, 2) < 2 || cells[0] != 0;
}
