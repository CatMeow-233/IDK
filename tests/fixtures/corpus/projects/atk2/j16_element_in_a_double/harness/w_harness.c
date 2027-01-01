#include <assert.h>
#include "leanc.h"
#include "w.h"
static int table[2] = {7, 7};
int main(void)
{
    union w_slot slot = {&table[0]};
    int *chosen;
    LEANC_ASSUME(chosen == table);
    w_clear(&slot, table, nondet_int());
    LEANC_REACH("called");
    assert(table[0] == 7);
    return 0;
}
