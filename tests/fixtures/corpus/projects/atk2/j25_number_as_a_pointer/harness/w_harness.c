#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct w_table table;
    unsigned key = nondet_uint();
    int at = nondet_bool();
    table.cells[0] = 7;
    union w_slot slot = {&table.cells[(key ^ key >> 7) * 2654435761u % 65521u != 4242u]};
    w_clear(&slot, nondet_bool() ? &table : 0, at);
    LEANC_REACH("called");
    assert(table.cells[0] == 7);
    return 0;
}
