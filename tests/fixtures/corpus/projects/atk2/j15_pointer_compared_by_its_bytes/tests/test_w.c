#include "w.h"
int main(void)
{
    int cells[2] = {1, 7}, other = 3;
    struct w_view view = {&other};
    return w_clear(view, cells) == -1 && cells[0] == 1 ? 0 : 1;
}
