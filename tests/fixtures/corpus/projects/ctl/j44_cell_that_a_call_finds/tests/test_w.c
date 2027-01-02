#include <assert.h>
#include "w.h"
int main(void)
{
    int cells[2] = {0, 0};
    assert(mark_slot(cells, 2, 1, cells) == 1 && cells[0] == 0 && cells[1] == 1 && mark_slot(cells, 2, 5, cells) == -1);
    return 0;
}
