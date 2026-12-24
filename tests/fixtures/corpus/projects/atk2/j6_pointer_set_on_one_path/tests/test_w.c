#include "w.h"
int main(void)
{
    int cells[2] = {1, 7};
    struct w_view view = {cells, 1};
    w_clear(&view);
    return cells[0] == 1 ? 0 : 1;
}
