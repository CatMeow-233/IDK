#include "w.h"
int main(void)
{
    struct w_cell cell = {"abc", NULL};
    struct w_cursor cursor = {cell.text};
    w_wipe(&cursor, 4);
    return w_empty(&cell) == 1 ? 0 : 1;
}
