#include <assert.h>
#include "w.h"
int main(void)
{
    struct w_table table = {{7, 7, 7, 7}};
    union w_slot slot = {&table.cells[1]};
    w_clear(&slot, &table, 1);
    assert(table.cells[0] == 7 && table.cells[2] == 0);
    return 0;
}
