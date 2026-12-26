#include <assert.h>
#include "w.h"
int main(void)
{
    static int cells[4];
    w_count(cells, 0);
    assert(cells[1] == 1 && cells[2] == 0);
    return 0;
}
