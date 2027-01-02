#include <assert.h>
#include "w.h"
int main(void)
{
    static int cells[3];
    struct holder h = {5, &cells[1], 7};
    w_keep(&h, cells, 4);
    assert(h.stamp == 0x400000005 && h.cell == cells && cells[0] == 1 && cells[1] == 0 && h.tail == 7);
    return 0;
}
