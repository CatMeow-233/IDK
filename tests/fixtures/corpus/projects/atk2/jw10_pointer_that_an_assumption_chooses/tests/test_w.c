#include "w.h"
int main(void)
{
    struct w_cell other = {.text = "x"}, cell = {.text = "abc", .next = &other};
    w_wipe(&cell, (struct w_part *)&cell, 4, 0);
    return w_empty(&cell) == 1 ? 0 : 1;
}
