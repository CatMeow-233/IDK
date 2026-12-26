#include <assert.h>
#include "w.h"
int main(void)
{
    int cells[2] = {0, 0};
    write_mark(cells, 0);
    assert(cells[0] == 1 && cells[1] == 0);
    return 0;
}
