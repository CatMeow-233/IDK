#include <assert.h>
#include "w.h"
int main(void)
{
    int cells[4] = {0, 0, 0, 0};
    assert(w_run(cells, 3) == 3 && cells[0] == 1 && cells[1] == 2 && cells[2] == 3);
    assert(w_run(cells, 4) == -1);
    return 0;
}
