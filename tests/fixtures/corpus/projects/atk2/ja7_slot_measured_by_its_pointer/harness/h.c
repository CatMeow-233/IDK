#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int cells[3] = {1, 2, 3};
    struct table table = {{cells, cells, cells, cells}};
    unsigned at = nondet_uint() % 4;
    table_set(&table.slots[at], &cells[2]);
    *table_get(&table, at) = 7;
    LEANC_REACH("stored");
    assert(cells[2] == 3);
    return 0;
}
