#include "w.h"
int main(void)
{
    struct w_cell cell = {.text = "abc"};
    w_wipe(&cell, 4, 0);
    return w_empty(&cell) == 1 ? 0 : 1;
}
