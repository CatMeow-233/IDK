#include "w.h"

int main(void)
{
    int cells[3] = {1, 2, 3};
    w_clear_first(cells, 3u, 1u);
    return cells[0] == 0 && cells[1] == 2 ? 0 : 1;
}
